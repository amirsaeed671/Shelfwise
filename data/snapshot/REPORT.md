# Snapshot report

Source: `off.csv.gz`
Rows scanned: 4,946,052
Shelf caps: {'supplements': 8000, 'snacks': 11000, 'drinks': 6000}
Products kept: 22,812
Time: 160 s

## Kept, by shelf

- supplements: 5,812
- snacks: 11,000
- drinks: 6,000

## Dropped, by first failing rule

Rules run in this order; each row is counted once, under the first rule it fails.

- `not_english_market`: 3,395,659
- `off_shelf_category`: 1,276,012
- `over_snacks_cap_least_scanned`: 80,226
- `bad_code`: 71,759
- `no_english_ingredients`: 40,704
- `over_drinks_cap_least_scanned`: 28,959
- `duplicate_name_brand`: 24,075
- `no_english_name`: 5,679
- `no_english_categories`: 167

Open Food Facts data © Open Food Facts contributors, ODbL (https://opendatacommons.org/licenses/odbl/1-0/).
