# Glossary

| Term | Meaning | Source terms |
|---|---|---|
| allergen | A fragrance substance the recipe card declares with its share in the product; the consumer chooses which ones to declare. | allergens (SRC-03@v1), alergen (SRC-05@v1) |
| API key | Use *client ID* and *role*: consumers authenticate with client credentials of the identity provider (CR-001). | X-Api-Key (SRC-01@v1), klucz API (SRC-02@v1) |
| approver | The person who approved the formula version a recipe card shows; the consumer may send the approver's name for the approver line (CR-002). | approverName (formula-maker, CR-002), Zatwierdził (SRC-05@v1) |
| batch | The amount of product one production run makes; the recipe card shows each ingredient's mass for it. | batchSize (SRC-03@v1), wielkość szarży (SRC-05@v1) |
| bill of materials (BOM) | The report that lists the parts of a razor configuration with their quantities and costs. | BOM (SRC-01@v1), zestawienie materiałowe (SRC-02@v1), bom (SRC-04@v1) |
| client ID | The identifier of a consumer's application in the identity provider; the service records it as the owner of each report. | – |
| component type | The kind of part in a razor configuration, from a closed list with Polish labels (handle – rączka, head – głowica, blade_set – ostrza, cartridge – wkład, guard – osłona). | componentType (SRC-04@v1), typ (SRC-06@v1) |
| configuration | One razor variant of the blade-maker product's razor configurator, whose parts the bill of materials lists. | configurationId (SRC-04@v1), konfiguracja (SRC-06@v1) |
| consistency check | A check the service makes on received values without applying a consumer's business rule, such as shares summing to 100 or a total equal to the sum of its lines. | – |
| consumer | A product that requests reports from the service through its API. | konsument (SRC-02@v1) |
| deviation | An approved departure of a formula version from the consumer's own rules, which the consumer may send for the recipe card to print as sent; the service does not check it (CR-002). | deviations (formula-maker, CR-002) |
| phase | A group of ingredients of a formula added together (A, B, C). | phase (SRC-03@v1), faza (SRC-05@v1) |
| raw material code | The consumer's code of the raw material that supplies an ingredient, which the consumer may send for the recipe card's composition row (CR-002). | rawMaterialCode (formula-maker, CR-002) |
| recipe card | The report that shows one version of a formula: its header, its composition by phase and its declared allergens. | recipe card (SRC-01@v1), karta receptury (SRC-02@v1) |
| report | One document of one report type, accepted at a consumer's request, generated asynchronously and kept for a limited time (CR-003). | report (SRC-01@v1), raport (SRC-02@v1) |
| report file | The rendered PDF or CSV file of a report, kept until the report expires. | – |
| report type | A kind of report a consumer can request, such as the recipe card or the bill of materials; each has one template and one output format. | template (SRC-01@v1), typ raportu (grilling 2026-12-09) |
| request count | The number of calls one consumer made to the API in one second of the database clock, kept until a purge runs more than a minute after that second. | – |
| role | A permission in a consumer's token that names what it may do, such as creating recipe cards (RecipeCard.Writer) or reading reports (Report.Reader). | – |
| superseding version | The newer formula version that replaces the one a recipe card shows, which the consumer may send for the card's header (CR-002). | supersededBy (formula-maker, CR-002) |
| template | The layout of one report type in its one format, maintained by the service team. | template (SRC-01@v1), szablon (SRC-02@v1) |
| template version | One numbered state of a template; a new version applies to reports created after it. | version (SRC-01@v1), szablon recipe-card v4 (SRC-05@v1) |
| job | Use *report*: the job ID that creating a report returns is the report's ID; the report's state tells how far its generation is (CR-003). | zadanie, identyfikator zadania (SRC-02@v2) |
| report input | The data a consumer sends to create a report, kept only until the report is rendered or fails (CR-003). | – |
| report state | How far a report is in its life: queued, generating, available, failed or expired (CR-003); the data model calls it report status. | status zadania (SRC-02@v2) |
| webhook | An address a consumer may give for the service to call when its report becomes available or fails; a later, optional capability (CR-003). | adres webhooka (SRC-02@v2) |
