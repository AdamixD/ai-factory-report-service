#!/usr/bin/env python3
"""agent guard – refuse an agent's shell command that bypasses the merge train (core ADR-0088, spec 464).

Usage: python3 scripts/hooks/agent_guard.py --format claude|copilot [--list FILE] < hook-input.json

A best-effort layer above `pre-push`, CI and the merge train, run as a tool hook: Claude Code's
`PreToolUse` (`.claude/settings.json`) and Copilot's `preToolUse` (`.github/hooks/af-guard.json`,
written by the Copilot target; it runs only where the organisation allows repository hooks, ADR-0105).
It reads the hook input on stdin (Claude: `tool_input.command`; Copilot: `toolArgs.command`, an
object or a JSON string), checks every simple command of the command against the deny list
`agent_guard.json` beside this file, and prints a deny in the asking tool's shape for the first rule
that matches. A command it cannot parse, an input without a command, a broken list or any error
gives no decision: the guard fails open and always exits 0 (Copilot denies a tool call on another
exit code). Standard library only; products receive it as a managed file.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

LIST = Path(__file__).with_name("agent_guard.json")
KINDS = ("push-protected", "delete-protected", "push-option", "push-plus-refspec", "hooks-path", "command")
SHELLS = {"bash", "sh", "zsh", "dash"}
# git's global options that take a value as the next word (`git -C dir push`)
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix", "--config-env"}
# `git push` options that take a value as the next word
PUSH_VALUE_OPTIONS = {"--repo", "--receive-pack", "--exec", "-o", "--push-option"}
# short `git push` options without a value; a cluster like `-uf` is read letter by letter
PUSH_SHORT_FLAGS = set("fnquvd46")
HOOKS_PATH = "core.hookspath"
# `git push`'s long options: git accepts a unique abbreviation of each (`--forc`), so the guard reads it as the
# option it stands for; an ambiguous one is refused by git itself and stays as written
PUSH_LONG_OPTIONS = (
    "--all", "--branches", "--prune", "--mirror", "--dry-run", "--porcelain", "--delete", "--tags",
    "--follow-tags", "--no-follow-tags", "--signed", "--no-signed", "--atomic", "--no-atomic", "--push-option",
    "--receive-pack", "--exec", "--repo", "--force", "--force-with-lease", "--no-force-with-lease",
    "--force-if-includes", "--no-force-if-includes", "--set-upstream", "--thin", "--no-thin", "--quiet",
    "--verbose", "--progress", "--no-progress", "--recurse-submodules", "--no-recurse-submodules", "--verify",
    "--no-verify", "--ipv4", "--ipv6",
)
# `git config` options whose value is the next word, and its subcommands that write or remove a value
CONFIG_VALUE_OPTIONS = {"--file", "-f", "--blob", "--type", "--default", "--comment", "--value", "--url"}
CONFIG_UNSET = {"--unset", "--unset-all", "unset"}
# the old option forms of `git config` that only read (their extra word is a value pattern, not a value)
CONFIG_READ = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "--list", "-l", "--edit", "-e",
               "--get-color", "--get-colorbool"}
CONFIG_SUBCOMMANDS = {"set", "unset", "get", "list", "edit", "rename-section", "remove-section", "get-color",
                      "get-colorbool"}


def long_option(word: str) -> str:
    """The `git push` long option a word stands for (its unique abbreviation expanded), without `=value`."""
    name = word.split("=", 1)[0]
    if name in PUSH_LONG_OPTIONS:
        return name
    candidates = [option for option in PUSH_LONG_OPTIONS if option.startswith(name)]
    return candidates[0] if len(candidates) == 1 else name


class ListError(Exception):
    """The deny list cannot be used."""


def load_list(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or not isinstance(data.get("rules"), list):
        raise ListError("schema 1 with a list of rules expected")
    seen: set[str] = set()
    for rule in data["rules"]:
        if rule.get("kind") not in KINDS:
            raise ListError(f"unknown kind {rule.get('kind')!r}")
        if rule.get("id") in seen:
            raise ListError(f"duplicate id {rule.get('id')!r}")
        if not rule.get("examples"):
            raise ListError(f"rule {rule.get('id')!r} has no example")
        seen.add(rule["id"])
    if not data.get("protected-branches"):
        raise ListError("no protected branches")
    return data


def command_of(payload: dict) -> tuple[str | None, str | None]:
    """The command and the working directory of a hook input, or None when it carries no command."""
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
    tool_input = payload.get("tool_input")
    if isinstance(tool_input, dict) and isinstance(tool_input.get("command"), str):
        return tool_input["command"], cwd
    args = payload.get("toolArgs")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            return None, cwd
    if isinstance(args, dict) and isinstance(args.get("command"), str):
        return args["command"], cwd
    return None, cwd


def split(command: str) -> list[list[str]]:
    """The simple commands of a shell command line (raises ValueError when it cannot be parsed)."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|\n")
    lexer.whitespace = " \t\r"  # a line break separates commands, so it is punctuation, not space
    lexer.whitespace_split = True
    lexer.commenters = ""
    commands: list[list[str]] = [[]]
    for token in lexer:
        if token and set(token) <= set(";&|\n"):
            commands.append([])
        else:
            commands[-1].append(token)
    return [words for words in commands if words]


class Context:
    """Where a command runs, to resolve a bare push and `--all` against the repository."""

    def __init__(self, cwd: str | None) -> None:
        self.cwd = cwd or os.getcwd()

    def git(self, cwd: str, *args: str) -> str | None:
        try:
            result = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return None
        return result.stdout.strip() if result.returncode == 0 else None

    def current_branch(self, cwd: str) -> str | None:
        return self.git(cwd, "symbolic-ref", "--short", "-q", "HEAD") or None

    def upstream_branch(self, cwd: str) -> str | None:
        upstream = self.git(cwd, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        return upstream.split("/", 1)[1] if upstream and "/" in upstream else None

    def local_branches(self, cwd: str) -> set[str]:
        out = self.git(cwd, "for-each-ref", "--format=%(refname:short)", "refs/heads")
        return set(out.split()) if out else set()

    def upstream_remote(self, cwd: str) -> str | None:
        branch = self.current_branch(cwd)
        return self.git(cwd, "config", "--get", f"branch.{branch}.remote") if branch else None

    def creates(self, cwd: str, remote: str, branch: str) -> bool:
        """Whether a push of `branch` to `remote` creates it: a configured remote without its remote-tracking
        branch (the bootstrap's first push, which `pre-push` allows too, ADR-0042). Unknown → False."""
        if self.git(cwd, "remote", "get-url", remote) is None:
            return False  # not a configured remote (a URL), or no repository
        return self.git(cwd, "rev-parse", "--verify", "-q", f"refs/remotes/{remote}/{branch}") is None


class Push:
    """A parsed `git push`."""

    def __init__(self, args: list[str]) -> None:
        self.options: list[str] = []
        self.positional: list[str] = []
        self.delete = False
        self.every_branch = False
        words = iter(args)
        only_positional = False
        for word in words:
            if only_positional or not word.startswith("-") or word == "-":
                self.positional.append(word)
            elif word == "--":
                only_positional = True
            elif word.startswith("--"):
                option = long_option(word)
                if option in PUSH_VALUE_OPTIONS and "=" not in word:
                    next(words, None)
                    continue
                self.options.append(option)
                if option == "--delete":
                    self.delete = True
                if option in ("--all", "--mirror", "--branches"):
                    self.every_branch = True
            elif word in PUSH_VALUE_OPTIONS:
                next(words, None)
            else:
                letters = word[1:]
                for index, letter in enumerate(letters):
                    if letter == "o":  # -o<value> or -o <value>
                        if index == len(letters) - 1:
                            next(words, None)
                        break
                    self.options.append(f"-{letter}")
                    if letter == "d":
                        self.delete = True
                    if letter not in PUSH_SHORT_FLAGS:
                        break
        self.refspecs = self.positional[1:]


def strip_heads(ref: str) -> str:
    return ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else ref


class Guard:
    def __init__(self, data: dict, context: Context) -> None:
        self.rules = data["rules"]
        self.protected = set(data["protected-branches"])
        self.context = context

    def check(self, command: str) -> tuple[dict, str] | None:
        """The first rule that denies a simple command of `command`, with that simple command."""
        cwd = self.context.cwd
        for words in split(command):
            words, cwd = self.unwrap(words, cwd)
            if not words:
                continue
            if words[0] in SHELLS and len(words) >= 3 and words[1] == "-c":
                inner = self.check_in(words[2], cwd)
                if inner:
                    return inner
                continue
            for rule in self.rules:
                if self.matches(rule, words, cwd):
                    return rule, " ".join(words)
        return None

    def check_in(self, command: str, cwd: str) -> tuple[dict, str] | None:
        saved = self.context.cwd
        self.context.cwd = cwd
        try:
            return self.check(command)
        finally:
            self.context.cwd = saved

    def unwrap(self, words: list[str], cwd: str) -> tuple[list[str], str]:
        """Drop `VAR=value` words, `env` with its options and `command`; follow `cd`."""
        while words:
            head = words[0]
            if "=" in head and head.split("=", 1)[0].replace("_", "").isalnum() and not head[0].isdigit():
                words = words[1:]
            elif head == "env":
                words = words[1:]
                while words and (words[0].startswith("-") or "=" in words[0]):
                    words = words[1:]
            elif head in ("command", "exec", "nohup", "time"):
                words = words[1:]
            elif head == "cd":
                target = words[1] if len(words) > 1 else os.path.expanduser("~")
                return [], os.path.normpath(os.path.join(cwd, os.path.expanduser(target)))
            else:
                break
        return words, cwd

    def git_call(self, words: list[str], cwd: str) -> tuple[str | None, list[str], list[tuple[str, str]], str]:
        """git's subcommand, its arguments, the `-c`/`--config-env` settings and the effective directory."""
        settings: list[tuple[str, str]] = []
        index = 1
        while index < len(words) and words[index].startswith("-"):
            word = words[index]
            name, _, inline = word.partition("=")
            if word in GIT_VALUE_OPTIONS and index + 1 < len(words):
                value = words[index + 1]
                index += 2
            else:
                value = inline
                index += 1
            if name == "-C":
                cwd = os.path.normpath(os.path.join(cwd, os.path.expanduser(value)))
            elif name in ("-c", "--config-env"):
                key = value.split("=", 1)[0] if name == "-c" or "=" in value else value
                settings.append((key.lower(), value))
        if index >= len(words):
            return None, [], settings, cwd
        return words[index], words[index + 1:], settings, cwd

    def matches(self, rule: dict, words: list[str], cwd: str) -> bool:
        kind = rule["kind"]
        if kind == "command":
            argv = rule["argv"]
            if argv[0] == "gh" and words[0] == "gh":
                rest = words[1:]
                # skip gh's global `-R/--repo <owner/name>` before the subcommand
                while rest and rest[0] in ("-R", "--repo"):
                    rest = rest[2:]
                return rest[: len(argv) - 1] == argv[1:]
            return words[: len(argv)] == argv
        if words[0] != "git":
            return False
        sub, args, settings, cwd = self.git_call(words, cwd)
        if kind == "hooks-path":
            if any(key == HOOKS_PATH for key, _ in settings):
                return True
            return sub == "config" and self.config_hooks_path(args, rule["allowed"])
        if sub != "push":
            return False
        push = Push(args)
        if kind == "push-option":
            return any(option in push.options for option in rule["options"])
        if kind == "push-plus-refspec":
            return any(ref.startswith("+") for ref in push.refspecs)
        if kind == "delete-protected":
            if push.delete:
                return any(strip_heads(ref) in self.protected for ref in push.refspecs)
            return any(ref.startswith(":") and strip_heads(ref[1:]) in self.protected for ref in push.refspecs)
        if kind == "push-protected":
            targets = self.destinations(push, cwd) & self.protected
            remote = push.positional[0] if push.positional else (self.context.upstream_remote(cwd) or "origin")
            return any(not self.context.creates(cwd, remote, branch) for branch in targets)
        return False

    def config_hooks_path(self, args: list[str], allowed: str) -> bool:
        """`git config` that sets `core.hooksPath` to anything but `allowed`, or unsets it (both forms of git
        config: the options `--unset`/`--add`/… and the subcommands `set`/`unset`)."""
        plain: list[str] = []
        unset = False
        words = iter(args)
        for word in words:
            name = word.split("=", 1)[0]
            if name in CONFIG_READ:
                return False  # a read never changes core.hooksPath
            if name in CONFIG_UNSET:
                unset = True
            elif name in CONFIG_VALUE_OPTIONS and "=" not in word:
                next(words, None)
            elif not word.startswith("-"):
                plain.append(word)
        if plain and plain[0] in CONFIG_SUBCOMMANDS:
            if plain[0] not in ("set", "unset"):
                return False  # get, list, edit, sections: no value of core.hooksPath is written
            unset = unset or plain[0] == "unset"
            plain = plain[1:]
        if not plain or plain[0].lower() != HOOKS_PATH:
            return False
        if unset:
            return True
        if len(plain) < 2:
            return False  # reading the value
        return plain[1].rstrip("/") != allowed

    def destinations(self, push: Push, cwd: str) -> set[str]:
        if push.delete:
            return set()
        if push.every_branch:
            return self.context.local_branches(cwd)
        if not push.refspecs:
            branch = self.context.upstream_branch(cwd) or self.context.current_branch(cwd)
            return {branch} if branch else set()
        found: set[str] = set()
        for ref in push.refspecs:
            ref = ref.lstrip("+")
            src, sep, dst = ref.partition(":")
            if sep and not src:
                continue  # a deletion
            target = dst if sep else src
            if target == "HEAD":
                target = self.context.current_branch(cwd) or ""
            found.add(strip_heads(target))
        return found


def decision(rule: dict, simple: str, form: str) -> dict:
    reason = f"agent guard, rule {rule['id']}: {rule['reason']} (command: {simple})"
    if form == "claude":
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": reason}}
    return {"permissionDecision": "deny", "permissionDecisionReason": reason}


def decide(payload: object, form: str, list_path: Path) -> dict | None:
    if not isinstance(payload, dict):
        return None
    command, cwd = command_of(payload)
    if not command:
        return None
    guard = Guard(load_list(list_path), Context(cwd))
    found = guard.check(command)
    return decision(*found, form) if found else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--format", choices=("claude", "copilot"), default="claude")
    parser.add_argument("--list", type=Path, default=LIST)
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 0  # a misconfigured hook never blocks a tool call
    try:
        result = decide(json.loads(sys.stdin.read() or "null"), args.format, args.list)
    except Exception:  # noqa: BLE001 – fail open: no decision on any error (ADR-0088)
        result = None
    if result is not None:
        print(json.dumps(result, ensure_ascii=False))
    elif args.format == "copilot":
        print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
