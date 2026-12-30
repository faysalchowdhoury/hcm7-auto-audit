# LinkedIn post

Attach the three images from `assets/` in order (fig1, fig2, fig3).

---

An intersection can report LOS C overall while four of its lane groups sit at LOS E.

That is the kind of thing a capacity review should surface automatically. hcm7-auto-audit is my open-source Python toolkit for that, with two parts:

🔹 An analysis engine: turning-movement counts in; delay, LOS, v/c, 95th percentile queue vs. turn-bay storage and MUTCD signal / all-way stop volume screening out
🔹 A QA/QC auditor: checks Synchro, HCS7 and SIDRA analyses for common coding errors

The attached figures come from the analysis engine, run on a hypothetical four-signal corridor:

▪️ Where the PM runs the same signal timing as the AM, one side-street lane group reaches v/c 1.35
▪️ 26 of 40 turn-bay peak hours have queues longer than the bay
▪️ One stop-controlled location meets signal volume warrants but not the all-way stop volume warrant, and another does the reverse

That demonstration data is synthetic. The engine is a screening tool with documented simplifications and has not been validated against HCS or field data. The separate QA/QC auditor is demonstrated on public NGSIM Peachtree data.

Code, tests, assumptions and limitations:
https://github.com/faysalchowdhoury/hcm7-auto-audit

If you review traffic studies: which check do you find yourself repeating by hand most often?

#TrafficEngineering #Transportation #HCM #MUTCD #Python #OpenSource
