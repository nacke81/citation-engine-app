# Slice 2: 20 random fit calls for the hand check (bar: 19 of 20 right)

Drawn with `random.Random(20261205).sample` from all 342 (Directory, business) pairs (171 Directories in `config/directory_fit.json` x 2 businesses). The verdict is `job/fit.py fit_verdict`; the data that decided it is the Directory entry in `config/directory_fit.json` and the business row's `category` (`config/businesses/<code>.json`). Mark each: right or wrong.

| # | Directory | business (category) | verdict | Directory fit data | basis |
|---|---|---|---|---|---|
| 1 | acompio.us | NM (marketing agency) | **fit** (fit) | `{"any": true}` | Catalog category general: a general local-business Directory |
| 2 | macraesbluebook.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["industrial supplier"]}` | Catalog niche-other; industrial suppliers Directory |
| 3 | where2go.com | NM (marketing agency) | **fit** (fit) | `{"any": true}` | Catalog category general: a general local-business Directory |
| 4 | agencyspotter.com | NM (marketing agency) | **fit** (fit) | `{"categories": ["marketing agency"]}` | agency Directory |
| 5 | activityhero.com | NM (marketing agency) | **no-fit** (off-category) | `{"categories": ["kids activities provider"]}` | Catalog niche-other; kids activities only (fit.py KNOWN) |
| 6 | yellowbook.com | NM (marketing agency) | **fit** (fit) | `{"any": true}` | Catalog category general: a general local-business Directory |
| 7 | localstack.com | NM (marketing agency) | **fit** (fit) | `{"any": true}` | Catalog category general: a general local-business Directory |
| 8 | nashvegas.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": []}` | Catalog niche-other; events and news site, not a listing Directory (t_d7a907d5) |
| 9 | usaypage.com | SCC (senior care consulting) | **fit** (fit) | `{"any": true}` | Catalog category general: a general local-business Directory |
| 10 | doctor.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["healthcare practice"]}` | Catalog health-senior-care; lists doctors and medical practices, not a consulting business |
| 11 | buildzoom.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["home services contractor"]}` | Catalog niche-other; contractors only (fit.py KNOWN) |
| 12 | threebestrated.com | SCC (senior care consulting) | **fit** (fit) | `{"any": true}` | Catalog category general: a general local-business Directory |
| 13 | upwork.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["marketing agency"]}` | freelancer and agency marketplace |
| 14 | yellowpagesdirectory.com | NM (marketing agency) | **fit** (fit) | `{"any": true}` | Catalog category general: a general local-business Directory |
| 15 | bbb.org | SCC (senior care consulting) | **fit** (fit) | `{"any": true}` | Catalog category general: a general local-business Directory |
| 16 | yalwa.com | SCC (senior care consulting) | **fit** (fit) | `{"any": true}` | Catalog category general: a general local-business Directory |
| 17 | getlistedusa.com | NM (marketing agency) | **fit** (fit) | `{"any": true}` | Catalog category general: a general local-business Directory |
| 18 | clutch.co | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["marketing agency"]}` | Seed says general, but Clutch is a B2B agency and services Directory; the NM row already exists |
| 19 | tuugo.us | NM (marketing agency) | **fit** (fit) | `{"any": true}` | Catalog category general: a general local-business Directory |
| 20 | agencyvista.com | NM (marketing agency) | **fit** (fit) | `{"categories": ["marketing agency"]}` | agency Directory |

Most Directories are general local-business Directories (`any`), so a plain random draw is mostly easy fits. These 20 more are drawn only from the Directories that are NOT `any` (the ones where a wrong call would matter), same seed method:

| # | Directory | business (category) | verdict | Directory fit data | basis |
|---|---|---|---|---|---|
| 1 | sortlist.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["marketing agency"]}` | agency-matching marketplace |
| 2 | alphalegal.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["law firm"]}` | Catalog category legal: law firm Directory |
| 3 | elder-care.us | SCC (senior care consulting) | **fit** (fit) | `{"categories": ["senior care consulting"]}` | Catalog category health-senior-care: senior-care providers and advisors |
| 4 | tripadvisor.com | NM (marketing agency) | **no-fit** (off-category) | `{"categories": ["hospitality and travel business"]}` | Seed says general, but Tripadvisor lists hotels, restaurants and attractions |
| 5 | expertise.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["marketing agency"]}` | ranked local-expert and agency Directory |
| 6 | opentable.com | NM (marketing agency) | **no-fit** (off-category) | `{"categories": ["restaurant"]}` | Catalog category restaurant: restaurant Directory |
| 7 | findhelp.org | SCC (senior care consulting) | **fit** (fit) | `{"categories": ["senior care consulting"]}` | Catalog health-senior-care; social-care finder, offers a provider claim |
| 8 | fixr.com | NM (marketing agency) | **no-fit** (off-category) | `{"categories": ["home services contractor"]}` | Catalog niche-other; contractor cost guides and pros |
| 9 | zocdoc.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["healthcare practice"]}` | Catalog health-senior-care; patient booking for medical practices |
| 10 | designrush.com | NM (marketing agency) | **fit** (fit) | `{"categories": ["marketing agency"]}` | agency rankings Directory (marketing, web, design) |
| 11 | activityhero.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["kids activities provider"]}` | Catalog niche-other; kids activities only (fit.py KNOWN) |
| 12 | houzz.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["home services contractor"]}` | Catalog niche-other; home-improvement pros |
| 13 | thumbtack.com | NM (marketing agency) | **no-fit** (off-category) | `{"categories": ["home services contractor"]}` | Catalog niche-other; home-service pros marketplace |
| 14 | everydentist.com | NM (marketing agency) | **no-fit** (off-category) | `{"categories": ["healthcare practice"]}` | Catalog health-senior-care; dentist Directory |
| 15 | agencyvista.com | NM (marketing agency) | **fit** (fit) | `{"categories": ["marketing agency"]}` | agency Directory |
| 16 | houzz.com | NM (marketing agency) | **no-fit** (off-category) | `{"categories": ["home services contractor"]}` | Catalog niche-other; home-improvement pros |
| 17 | macraesbluebook.com | NM (marketing agency) | **no-fit** (off-category) | `{"categories": ["industrial supplier"]}` | Catalog niche-other; industrial suppliers Directory |
| 18 | tripadvisor.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["hospitality and travel business"]}` | Seed says general, but Tripadvisor lists hotels, restaurants and attractions |
| 19 | expertise.com | NM (marketing agency) | **fit** (fit) | `{"categories": ["marketing agency"]}` | ranked local-expert and agency Directory |
| 20 | thumbtack.com | SCC (senior care consulting) | **no-fit** (off-category) | `{"categories": ["home services contractor"]}` | Catalog niche-other; home-service pros marketplace |

Every non-`any` pair (96) is also in the data file; the 8 agency Directories (positive control):

| Directory | SCC | NM |
|---|---|---|
| goodfirms.co | off-category | fit |
| upwork.com | off-category | fit |
| sortlist.com | off-category | fit |
| designrush.com | off-category | fit |
| agencyspotter.com | off-category | fit |
| agencyvista.com | off-category | fit |
| expertise.com | off-category | fit |
| techbehemoths.com | off-category | fit |
