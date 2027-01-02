// The rule book as built from wiki/rulings.toml, and the headings that order it.
/* ==========================================================================
   DATA: built from wiki/rulings.toml and the withdrawn archive (site_views.py)
   ========================================================================== */
const RAW_DATA = await fetch("/admin/data/rulings.json", { cache: "no-cache", credentials: "same-origin" }).then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json(); }).catch(e => { document.getElementById("coverage").textContent = "Could not read rulings.json"; throw e; });

/* Category → topic → rule numbers; each line's text is the rule's own */
const GUIDE_TEXT = `
#The eight rules
:Safety
74
1
12
4
10
6
:The owner
21
71
#Retired
:Merged into a kept rule (2026-12-23)
5
7
8
9
16
17
18
22
26
30
47
54
62
63
65
72
73
78
:Moved to a guide, skill or record (2026-12-23)
14
19
23
25
27
31
35
37
38
46
51
52
55
58
60
61
66
67
69
80
81
82
:Dropped (2026-12-23)
13
15
24
28
29
32
34
40
41
42
50
56
59
68
75
76
77
79
:Retired earlier
49
44
45
53
43
11
20
33
36
39
57
2
3
48
70
64
`;


export { RAW_DATA, GUIDE_TEXT };
