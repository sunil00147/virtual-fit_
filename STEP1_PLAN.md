# Step 1: Requirements and Success Criteria

## Objective

Define measurable requirements for product-image preprocessing and VTON-readiness before architecture or implementation.

## Scope for Step 1

- Document upload and processing requirements.
- Define format and corruption validation.
- Define resolution, dimension, and aspect-ratio checks.
- Define image-quality and texture-analysis criteria.
- Define product-category validation.
- Define VTON suitability criteria.
- Define Accept/Fix/Reject behavior.
- Define automated-enhancement policy.
- Define processing-result fields.
- Define original, processed, and generated asset separation.
- Define the optional catalog/lifestyle generation scope.
- Define operator review workflow and acceptance criteria.

## Confirmed scope

- Supported formats: JPEG/JPG, PNG, and WEBP.
- Operator review UI is required.
- Catalog/lifestyle generation is included in MVP.
- Gemini API is for testing/benchmarking only.
- A replacement Gemini key must be stored outside source control through environment variables or a secret manager.
- Thresholds and success targets are to be proposed and validated.

## Category taxonomy

### Upper Body

Blazer, Chiffon Top, Chinese Shirt, Crop Top, Feeding Top, Hoodie, Jacket, Kurta, Kurti, Polo Shirt, Poncho, Shirt, Short Kurta, Short Kurti, Short Top, Shrug, Single Top, Sweatshirt, T-Shirt, Top, Tunic, Waistcoat, Western Top.

### Lower Body

Cargo Pants, Cotton Trousers, Jeans, Jogger, Legging, Palazzo, Pants, Torned Jeans, Track Pants, Trousers.

### Shorts

Biker Shorts, Short, Track Short, Skirt.

### Dress

Aline, Anarkali, 2 Piece Set, 3 Piece Set, 3pc cotton suits, Churidar, Co-ord Set, Coat Model Frock, Cotton 3 piece set, Cotton Frock, Dress, Dupatta, Embroidery Work Long Frock, Ethnic Wear, Feeding Dress, Feeding Frock, Feeding Gown, Floral Frock, Frock, Gown, Half Saree, Jumpsuit, Kaftan, Kurti 3 Piece Set, Kurti Set, Lehenga, Long Frock, Long Frock with Dupatta, Maxi Frock, Mul Mul Cotton Frock, One Piece Dress, Party Wear, Party Wear 3 Piece Suits, Salwar, Saree, Sharara, Sharara 3 Piece Set, Thermal Wear, Umbrella Set, Velvet Frock.

### Swimwear

Maintain Swimwear as a separate category.

## Step 1 tasks

1. Create a requirements matrix with source, requirement, priority, owner, and acceptance evidence.
2. Confirm and normalize the final category taxonomy.
3. Define format/corruption validation behavior.
4. Define minimum resolution, dimensions, orientation, and aspect-ratio rules.
5. Define quality and texture measures and score semantics.
6. Define category match/mismatch/unknown/low-confidence behavior.
7. Define VTON suitability factors and Accept/Fix/Reject routing.
8. Define automated-enhancement eligibility and prohibited transformations.
9. Define re-validation after enhancement.
10. Define the processing-result schema and required human-readable reasons.
11. Define immutable originals and separation of processed/generated assets.
12. Define catalog/lifestyle MVP outputs and review/approval rules.
13. Create a dataset and evaluation plan.
14. Propose initial numeric targets from baseline tests.
15. Obtain sign-off for requirements and unresolved assumptions.

## Proposed success evidence

- Traceable requirements matrix.
- Final taxonomy and mapping rules.
- Documented technical validation rules.
- Documented quality/texture score definitions.
- Category and VTON outcome/state definitions.
- Accept/Fix/Reject policy.
- Enhancement policy.
- Processing-result field definitions.
- Dataset and evaluation plan.
- Baseline metrics and proposed accuracy/latency/throughput targets.
- Operator review workflow.
- Step 1 sign-off checklist.

## Open items

- Upper Body list is captured; final normalization and category-mapping approval is required.
- No separate Mixed/Sets category; all unique names are retained under Dress.
- Dataset size, category distribution, label coverage, and label quality.
- Minimum usable resolution and accepted aspect ratios.
- Accuracy, latency, throughput, and human-review targets.
- Gemini test model/API identifier and data-handling approval.
- VTON API/interface role and documentation.
- Operator override and audit requirements.

## Dataset assessment: ecomm.items.csv

- File size: approximately 54.1 MB.
- Rows: 3,162.
- Columns: 1,173 flattened/export columns.
- All 3,162 rows have 1,173 columns.
- Item name: 3,157 non-empty rows and 130 unique values.
- `item_image`: 3,092 non-empty rows, 2,893 unique values, 70 blank rows, 26 placeholder values, and 2 other non-URL values.
- Image URLs: 3,064; of those, 3,052 appear JPEG, 7 JPG, and 5 PNG based on URL extensions. No WEBP URLs were identified by URL extension.
- Lifecycle `status`: 2,907 approved and 255 deleted.
- The `status` field is lifecycle data, not a quality, VTON-suitability, or Accept/Fix/Reject label.
- No columns were found for quality, VTON suitability, blur, resolution, texture, Accept/Fix/Reject, or review labels.
- `category` is noisy: 147 unique values and broad values such as "Mens Clothing", "Women's Clothing", and inconsistent entries.
- `item_category` is not reliable as the garment taxonomy: 68 unique values, including fit/style/material-like values.
- `item_name` is the most usable existing label for category mapping.
- Initial exact mapping of supplied taxonomy names gives approximately:
  - Upper Body: 1,571 rows, plus 91 rows labeled `Kurta` that should be included by the corrected mapping.
  - Lower Body: 536 rows.
  - Dress: 626 rows.
  - Shorts: 194 rows.
  - Swimwear: no exact supplied-name matches identified.
  - Unmapped/noise/variant rows remain.

## Dataset conclusions for Step 1

1. Use `item_name` as the starting garment label, not `category` or `item_category`.
2. Normalize spelling variants and test/noise values before category metrics.
3. Treat image URLs as candidate data; verify downloadability, duplicates, corrupt files, dimensions, formats, and redirects.
4. Create explicit quality, texture, VTON-suitability, and Accept/Fix/Reject labels; the CSV does not contain them.
5. Confirm swimwear labels and whether swimwear images exist under another name or are absent.
6. Confirm whether deleted rows should be excluded and whether lifecycle status is independent of image quality.
7. Use an approved, quality-balanced sample for Gemini benchmarking rather than assuming the distribution represents the target population.

## Security note

Do not place API keys in repository files, logs, prompts, or planning documents. Revoke exposed credentials and use replacement credentials only through secure environment configuration.

## Boundary

This is planning only. No architecture, code, model integration, enhancement, or dataset implementation begins in this folder.
