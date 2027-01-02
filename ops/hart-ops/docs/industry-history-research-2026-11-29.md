# Industry history research (2026-11-29)

Proposed history rows for six layout industries, for the data review lane R3: eras, owners, sources and a verified flag. Nothing here is in a data file yet; the owner confirms each industry's rows.

archive-researcher report for R3 (2026-11-29 00:04), read-only. Web facts come from search summaries and a few fetches; the data lane re-opens each source before copying. The owner confirms each industry's rows.

Columns: industry_id,era_from,era_to,owner_name,text,source,verified

ARISTECH: the two repo texts describe different things. crew.json (plasticizers; acrylic sheet and polypropylene from other plants) is right for the Neville Island plant. industry_notes.csv line 2 ("major producer of acrylic sheet...") is true of the company, not the island plant: sheet was cast at Florence, KY (FY1997 10-K405). Notes line 3 (cast sheet began 1969; USS Chemicals heritage): press release says first shipment 1970; no source ties it to USS Chemicals: sts-only. Unverified: PC&C anhydrides on the island in the 1950s; how US Steel got the island works; the 1995 Ashland sale date (lawinsider TOC only).
aristech,1966,1986,United States Steel (USS Chemicals Division),"The Neville Island chemical works was operated by US Steel's USS Chemicals Division, which USX formed in 1966.",https://www.sec.gov/Archives/edgar/data/0000804104/000095012898000667/0000950128-98-000667.txt; https://www.toxicdocs.org/d/n9YEdOxqzdNkMRMRJ6bDjNXBw,yes
aristech,1986,1990,Aristech Chemical Corp. (USX subsidiary),"Aristech Chemical was incorporated on 14 Oct 1986 as a USX subsidiary and took over the USS Chemicals Division's assets on 4 Dec 1986.",10-K405 above,yes
aristech,1990,2000,Aristech Chemical Corp. (Mitsubishi Corporation),"Mitsubishi Corporation and Aristech management bought Aristech on 7 Mar 1990. Through 2000 the island plant made plasticizers, about 210 million lb a year in 1997, by batch process.",10-K405 above; https://www.sec.gov/Archives/edgar/data/0000804104/000095012899000894/0000950128-99-000894.txt,yes
aristech,1986,1997,Aristech Chemical Corp.,"Company-wide, Aristech sold acrylic sheet, but the sheet was cast at Florence, Kentucky, not on Neville Island. The acrylic division became Aristech Acrylics LLC in Oct 1997.",10-K405 above,yes (company-level, not the island plant)
aristech,1986,2000,Aristech Chemical Corp.,"The Neville Island plant made plasticizers for flexible vinyl (PVC). Aristech's acrylic sheet and polypropylene came from other plants.",10-K405 above; crew.json,yes (recipe and end uses sts-only)
aristech,2000,2007,Sunoco Inc.,"Sunoco bought Aristech Chemical Corp. from Mitsubishi in Nov 2000 for $695 million; Neville Island was one of five Aristech plants in the deal.",https://www.ogj.com/refining-processing/petrochemicals/article/17252304/sunoco-to-acquire-aristech,yes
aristech,2003,2007,Sunoco,"Sunoco sold its plasticizer business to BASF in 2003 and stopped making plasticizers at Neville Island by March 2007.",https://www.epa.gov/hwcorrectiveactioncleanups/epa-rcra-id-pad004334157,yes (one source; confirm)
aristech,2007,2019,Ashland,"The facility was sold to Ashland in Dec 2007 and used as a terminal for BASF shipping.",EPA above,yes (one source; outside layout era)
aristech,2019,present,INEOS Composites,"INEOS bought Ashland's composites business in September 2019, and the island plant probably came with it: a 2023 state fact sheet names INEOS Composites as the operator.",https://www.ineos.com/news/ineos-completes-the-acquisition-of-the-ashland-composites-business; https://files.dep.state.pa.us/water/Wastewater%20Management/eDMRPortalFiles/Permits/PA0003832_FACT_SHEET_20230830_DRAFT_V2.pdf,"unverified (added 2027-01-02: the plant's part in the 2019 sale is inferred; outside layout era)"
aristech,1970,1997,Aristech Acrylics (Florence KY; company-level),"The first customer shipment of continuous-cast acrylic sheet was in 1970.",https://prnewswire.com/news-releases/aristech-surfaces-commemorates-50-years-of-surface-solutions-301153715.html,yes for 1970

SHENANGO
shenango,1929,1936,Davison Coke & Iron,"Davison Coke and Iron bought the old blast furnace site on the east end of Neville Island in 1929 and built coke ovens.",crew.json only,sts-only
shenango,1936,1962,Pittsburgh Coke & Iron then Pittsburgh Coke & Chemical (about 1942),"The company reorganized in 1936 and was named Pittsburgh Coke & Chemical about 1942.",crew.json; https://digital.library.pitt.edu/islandora/object/pitt:8223.6332.RR,sts-only for 1936
shenango,1962,2016,Shenango Inc.,"Shenango Furnace bought Pittsburgh Coke & Chemical in 1962 and kept making coke on the island until early 2016.",https://19january2021snapshot.epa.gov/hwcorrectiveactionsites/hazardous-waste-cleanup-shenango-incorporated-neville-island-pennsylvania_.html; https://www.cbsnews.com/pittsburgh/news/coke-plant-shutdown-draws-mixed-emotions/,yes
Disagreements: repo says Shenango bought only the coke-and-iron works; EPA says the company (repo wording plausible, unsourced). Notes line 2 says PC&C made cement: no source, probably wrong.

CALGON CARBON
calgon,1942,1965,Pittsburgh Coke & Chemical (Pittsburgh Activated Carbon from early 1960s),"Pittsburgh Coke & Chemical developed coal-based activated carbon for gas masks in 1942.",https://www.referenceforbusiness.com/history/Ca-Ch/Calgon-Carbon-Corporation.html; https://en.wikipedia.org/wiki/Calgon_Carbon,yes
calgon,1965,1968,Calgon Corporation,"Calgon Corporation bought Pittsburgh Activated Carbon in 1965.",Wikipedia,yes
calgon,1968,1985,Merck & Co.,"Merck bought Calgon Corporation in 1968 and its carbon division became Calgon Carbon.",https://encyclopedia.com/books/politics-and-business-magazines/calgon-carbon-corporation,yes
calgon,1985,2018,Calgon Carbon Corporation,"A management buyout in 1985 created Calgon Carbon Corporation, which went public in 1987.",encyclopedia.com,yes
calgon,2018,present,Kuraray Co.,"Kuraray acquired Calgon Carbon in March 2018.",Wikipedia,yes (outside layout era)
Disagreement: repo "independent public company in 1987" is the IPO; independence was the 1985 buyout.

KOSMOS CEMENT
kosmos,1905,1957,Kosmos Portland Cement Co.,"Kentucky's only Portland cement maker shipped from Kosmosdale from 1905; K-named boats towed cement and rock.",https://history.ky.gov/markers/kosmosdale-est-1905; https://www.kosmoscement.com/?p=5603,yes
kosmos,1957,1984,sold 1957 (buyer sources differ: Flintkote per Wikipedia),"The Horner heirs sold the company in 1957; a new kiln line came in 1974.",marker; kosmoscement.com,yes
kosmos,1984,2020,Kosmos Cement Co. (Moore McCormack 1984; later CEMEX),"A two-year strike hit the plant in 1982.",marker; https://www.justice.gov/usao-wdky/pr/kosmos-cement-company-dba-cemex-voluntarily-pleads-guilty-violating-mine-safety-and,yes (owner chain to check)
kosmos,2020,present,Eagle Materials Inc.,"Eagle Materials bought Kosmos Cement in 2020.",kosmoscement.com,yes
"Ohio River lock and dam cement": sts-only.

FERRELLGAS (no living person's name in public text)
ferrellgas,1939,1965,A.C. Ferrell Butane Gas Co.,"Founded in 1939 as A.C. Ferrell Butane Gas Company in Atchison, Kansas.",https://en.wikipedia.org/wiki/Ferrellgas,sts-only until a primary source
ferrellgas,1965,1994,Ferrell family,"The founder's son took over in 1965 and grew it through propane dealer acquisitions.",Wikipedia,sts-only
ferrellgas,1994,present,Ferrellgas Partners L.P.,"Units began trading on the NYSE in June 1994; employees became owners through an ESOP in 1998.",Wikipedia,sts-only until an SEC filing

A. STUCKI CO.
stucki,1911,present,A. Stucki Company,"A Pittsburgh-based rail parts supplier dating from 1911.",https://prnewswire.com/news-releases/a-stucki-company-announces-appointment-of-john-obryan-as-ceo-301292989.html,yes for 1911 and Pittsburgh
stucki,2020s,present,Stellex Capital Management,"All divisions operate under the A. Stucki Company name from 1 Jan 2025.",https://www.railwayage.com/news/a-stucki-co-announces-corporate-rebranding/,yes-weak
Founder name and side-bearing claims: sts-only.
