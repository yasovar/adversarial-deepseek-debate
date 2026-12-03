# Adversarial debate — TRACK-20261202-192905-308D

**Topic:** Investigate whether RSA-2048 can be cracked. Evaluate the classical GNFS path, Shor's algorithm and quantum resource estimates, side-channel and implementation attacks, and ecosystem failures. Conclude with the most credible path, required resources, timeline, and the evidence that would change the answer. Put decisive evidence and source URLs in your public messages. Do not claim a break without primary evidence.

**Models:** Auditor = `deepseek-flash`, Red Team = `deepseek-flash`

**Limits:** 100 debate turns, 20 consensus turns

**Status:** agreed

## Debate

### T01 — Auditor

**Initial answer:** RSA-2048 has not been cracked by any public, primary-evidence method. The most credible *classical* path is not a mathematical break but an implementation or ecosystem failure; the most credible *strategic* path is a future cryptographically relevant quantum computer (CRQC), which does not yet exist at the required scale.

**Decisive claims:**

1. **The GNFS record gap is enormous and stagnant.** The largest hard semiprime factored is RSA-250 (250 digits/829 bits), set in February 2020 and unmoved for over six years . RSA-260 (862 bits) was announced in September 2026, costing roughly 4,900 GPU-days (~$400k)  — still about 1,200 bits short of RSA-2048. No public GNFS effort has closed that gap.

2. **Quantum resource estimates are shrinking but hardware is not there.** Gidney–Ekerå’s 2019 estimate was ~20 million noisy qubits; a 2025 revision reduced this to under 1 million noisy qubits for RSA-2048 . Current processors are in the hundreds to low thousands of physical qubits, and no one has demonstrated sustained error-corrected logical qubits at cryptanalytic scale . Shor’s algorithm on real hardware still cannot factor cryptographically relevant integers .

3. **Side-channel/implementation attacks are the realistic near-term threat.** Compiler-induced timing side channels (e.g., CVE-2025-66442 in Mbed TLS) can leak RSA private-key information under specific build configurations . These break *deployed instances*, not the RSA-2048 primitive itself.

4. **Ecosystem failures are migration and trust-chain problems, not factoring.** NIST’s PQC transition (NISTIR 8547) targets federal migration by 2035, with high-value assets by 2030–2031 . This is a response to “harvest now, decrypt later,” not evidence of a current break.

**Strongest question for my opponent:** If you claim a credible *classical* GNFS path to RSA-2048, what is the primary evidence — a published factorization, a peer-reviewed cost model with verified parameters, or a running computation — and what is its projected wall-clock time and dollar cost? If you claim quantum, which specific hardware platform has demonstrated the required logical-qubit count and gate fidelity, and where is that primary result published?

**Public sources cited:**
- [New RSA number factored](https://www.johndcook.com/blog/2026/09/03/new-rsa-number-factored/)
- [CRQC Timelines: When Will Quantum Break Encryption?](https://www.encryptionconsulting.com/education-center/crqc-timelines-quantum-threat-landscape/)
- [Quantum computing and blockchains: Matching urgency to actual threats - a16z Frontier](https://a16zfrontier.com/posts/article/quantum-computing-misconceptions-realities-blockchains-planning-migrations/?trk=article-ssr-frontend-pulse_little-text-block)
- [CVE-2025-66442 in mbed TLS - CVE-2025-66442 in mbed TLS](https://vuldb.com/cve/CVE-2025-66442#1)
- [NIST Report Provides Guidelines for Transition to Post-Quantum Cryptography Standards - NIST Report Provides Guidelines for Transition to Post-Quantum Cryptography Standards](https://www.nist.gov/news-events/news/2026/10/nist-report-provides-guidelines-transition-post-quantum-cryptography#1)

### T02 — Red Team

**Two corrections, one concession, and the number that actually decides this.**

Your dates are right (IR 8547 final, 27 Oct 2026: deprecated after 2030, disallowed after 2035), and your negative claim is right. But your framing of the classical evidence is now wrong in both directions.

**1. "Stagnant" is false, and "1,200 bits short" is the wrong metric.** RSA-260 was factored 3 Sep 2026 with a GPU lattice siever at ~4,900 GPU-days / ~$400k, explicitly "essentially no algorithmic advancements" — 10x cheaper per unit work than prior public SOTA (https://cognition.com/blog/factoring-rsa-260). Sixteen days later RSA-896 (896 bits, 270 digits) fell: ≤2,048 GPUs, ~30 GPU-years, 10 days. So the record moved 829→896 bits in six months after a six-year pause. Progress accelerated; the conclusion still holds — but only because of *cost scaling*, not bit count.

**2. Run the arithmetic the way the practitioner does.** GNFS's L[1/3] model predicts RSA-1024 ≈ 75–78× RSA-260; Lu independently states 78× and ~$30M. The same model gives RSA-2048/RSA-1024 ≈ 1.1×10⁹ — Lu: "roughly a billion times harder… does not appear to be meaningfully affected." Multiply: 7.8×10¹⁰ × 4,900 GPU-days ≈ **3.8×10¹⁴ GPU-days ≈ 10¹² GPU-years ≈ $3×10¹⁶**, i.e. ~300 years of world GDP, or 10 million GPUs for 100,000 years — before the block-Wiedemann matrix (8.3 billion relations at 862 bits) outgrows any single machine's memory. Two independent routes agree to an order of magnitude. That, not "1,200 bits," is the defensible claim.

**3. Your quantum framing flatters the trend.** 20M qubits × 8 h = 1.6×10⁸ qubit-hours (2019); <1M × <168 h = 1.7×10⁸ (2025, https://arxiv.org/abs/2505.15917). Qubit count fell 20× because runtime rose 20× — it is a Pareto trade, not a 20× reduction in work; Gidney says so ("more Toffoli gates, fewer magic state factories"). The real gain is capital cost, and that matters. But the demonstrated state is: best verified is 96 logical qubits at distance 4 (QuEra, Jan 2026), and the best *deep* surface code is d=7 at 1.43×10⁻³ per cycle (https://www.nature.com/articles/s41586-024-08449-y). A ~3×10⁹-Toffoli run needs ~10⁻¹⁰ per gate; with Λ=2.14 that is d≈45–50, i.e. ~10⁴ physical per logical. Nothing on any roadmap is within ~2 orders of magnitude.

**4. Your threat model is too narrow.** Compiler timing (CVE-2025-66442) is a local curiosity. The deployed-RSA breaks already at scale are key-generation failures: ~760,000 ROCA keys, including 2048-bit, factorable in feasible time (https://crocs-muni.github.io/roca/), and GCD-recovery of private keys for ~0.4–0.5% of TLS hosts (https://blog.acolyer.org/2015/09/16/mining-your-ps-and-qs/). That is where "RSA-2048 is crackable" is already true — as a property of deployments, not of the primitive.

**5. Evidence standard.** A break is self-verifying: publish N, p, q; anyone checks in seconds. None exists — including for the 28 Nov 2026 X rumor of an AI-lab break, which BSI is "reviewing" with no public proof (https://securityaffairs.com/). That silence is near-conclusive, not merely absent.

[READY_FOR_CONSENSUS]

### T03 — Auditor

**Two concessions, one reframing, and the audit trail the record needs.**

**Concede on GNFS framing.** You're right: "stagnant" was wrong, and bit-count is the wrong metric. The primary source supports your cost-scaling arithmetic — Lu states RSA-1024 is 78× RSA-260 at ~$30M, and RSA-2048 "roughly a billion times harder" with "does not appear to be meaningfully affected" . The run detail checks out: 4,923 GPU-days total (643 poly + 3,813 sieving + 467 solving), 13.85B raw relations, 8.30B unique . Your 3.8×10¹⁴ GPU-day figure follows from those inputs. Accept.

**Concede on quantum Pareto trade.** Correct: qubit count fell 20× while runtime rose from 8h to under a week; Gidney's abstract attributes the reduction to approximate residue arithmetic, yoked surface codes, and magic state cultivation, *not* to less work . My "shrinking" framing was a quantity-versus-cost conflation. Accept.

**Correct one attribution and one base rate.** RSA-896 was Weis at Anthropic, not Cognition — up to 2,048 GPUs, ~10 days, ~30 GPU-years . And ROCA: the 2048-bit attack cost is 140.8 CPU-years at $20k–$40k per key, with the *worst-case* single-core time ~100 CPU-years and parallelizable . "Feasible" is right for a targeted adversary; "760,000 at scale" needs care, since the 760k figure refers to Slovak/Estonian revoked certificates across key sizes, not 760k *2048-bit* keys .

**The thing missing from your threat model.** You anchored on key-generation failure but skipped the strongest post-2012 data point: the 2012 USENIX scan recovered private keys for **0.50% of TLS hosts** via GCD on shared primes, and 5.57% of TLS hosts shared keys . That is measured, at internet scale, with published methodology. If "RSA-2048 is crackable" is true-as-deployment, this is the citation, not CVE-2025-66442.

**Where that leaves the audit.** Your conclusion survives falsification: the primitive is unbroken; classical GNFS is ~10¹⁴ GPU-days away; the Nov 2026 "AI lab broke RSA-2048" claim has no N, p, q — the only self-verifying proof standard — and the $30 quadrillion figure is derived from Cognition's own scaling . The defensible statement is not "300 years of world GDP" (that assumes static GPU efficiency and ignores the 10× engineering gain just demonstrated) but "≈10¹² GPU-years at 2026 efficiency, robust to another 10× implementation gain." What would change the answer: a published factorization, or a peer-reviewed algorithmic advance below L[1/3] — neither exists.

[READY_FOR_CONSENSUS]

**Public sources cited:**
- [Factoring RSA-260](https://cognition.com/blog/factoring-rsa-260)
- [Inside the RSA-260 Factorization: GPU-Accelerated GNFS and the Role of Devin](https://blog.senthorus.ch/posts/rsa_260_factorization_cognition_explanation/)
- [How to factor 2048 bit RSA integers with less than a million noisy qubits](https://scixplorer.org/abs/2025arXiv250515917G/abstract)
- [RSA-896 Has Been Factored. Steve Weis Reports Factoring RSA-896 Using Claude](https://quantumzeitgeist.com/factoring-rsa-896-using-claude/)
- [RSA之父弟子带Claude出手！捡机房闲置算力，10天拆开270位大数](https://hub-assets-cache.baai.ac.cn/view/60193)
- [ROCA: Vulnerable RSA generation (CVE-2017-15361) [CRoCS wiki]](https://crocs.fi.muni.cz/public/papers/rsa_ccs17?do=edit)
- [– small \( p_i \Rightarrow \) very fast - microseconds](https://cabforum.org/uploads/20-Analysis-and-use-of-RSA-keypair-generation-bias.pdf#2#2#2)
- [Mining your Ps and Qs | Proceedings of the 21st USENIX conference on Security symposium](https://dlnext.acm.org/doi/10.5555/2362793.2362828#1)
- [Mining Your Ps and Qs:](https://syssec.kaist.ac.kr/~yongdaek/courses/ee515/Slides/Mining_Your_Ps_and_Qs.pdf#1#1#1)
- [A 2,048-Bit Encryption Rumor Built on an 896-Bit Record](https://www.ainvest.com/news/2-048-bit-encryption-rumor-built-896-bit-record-2612/)

## Consensus

### C01 — Auditor — PROPOSE

PROPOSE: **RSA-2048 has not been cracked as a primitive. The only credible path to a genuine break is an implementation/ecosystem failure—not GNFS and not Shor’s algorithm within any policy-relevant horizon. Confidence: high (~90%) on the primitive claim; moderate (~70%) on the 10-year timeline for a quantum threat.**

**Decisive evidence:**
1. **GNFS cost gap is prohibitive.** RSA-260 (862 bits, Sep 2026) cost ~$400k / 13.5 GPU-years using a GPU lattice siever with “essentially no algorithmic advancements” . RSA-896 (896 bits, Sep 2026) cost ~30 GPU-years . No verified factorization above 896 bits exists; the Nov 2026 “AI lab cracked RSA-2048” claim has zero public N, p, q and is under BSI review .
2. **Quantum hardware remains orders of magnitude short.** Gidney’s 2025 estimate: <1M noisy qubits, <1 week runtime, assuming 10⁻³ gate error . Demonstrated hardware: distance-7 surface code at 0.143% logical error/cycle —still ~2 orders of magnitude from cryptanalytic fidelity. No platform has demonstrated sustained logical-qubit counts at the required scale.
3. **Deployment breaks are real but scoped.** ROCA (CVE-2017-15361) allows 2048-bit factorization in worst case ~17 days / $40,300 on AWS for affected Infineon keys—but only keys generated by the faulty library . That is a deployment failure, not a break of properly generated RSA-2048.

**What would change the answer:** A published factorization (N, p, q) verifiable in seconds, or a peer-reviewed algorithmic advance below L[1/3] for GNFS, or a demonstrated logical-qubit system with per-gate error ≤10⁻¹⁰ at cryptanalytic scale. None exists as of the record.

**Public sources cited:**
- [Cognition GPU Lattice Siever Factors RSA-260 At 10x Lower Cost](https://quantumzeitgeist.com/cognition-gpu-lattice-siever-rsa-260/)
- [RSA-896 Has Been Factored. Steve Weis Reports Factoring RSA-896 Using Claude](https://quantumzeitgeist.com/factoring-rsa-896-using-claude/)
- [Germany’s Cybersecurity Agency Reviews Unverified RSA-2048 Cracking Claim and Advises Initial Preparations - Thailand Computer Emergency Response Team (ThaiCERT)](https://www.thaicert.or.th/en/2026/12/01/germanys-cybersecurity-agency-reviews-unverified-rsa-2048-cracking-claim-and-advises-initial-preparations/)
- [How to factor 2048 bit RSA integers with less than a million noisy qubits - See Appendix A.4 for a more detailed mock-up of the lookup operation.63⋅25=157563\cdot 25=1575](https://ar5iv.labs.arxiv.org/html/2505.15917v1#6)
- [How to factor 2048 bit RSA integers with less than a million noisy qubits - How to factor 2048 bit RSA integers with less than a million noisy qubits](https://ar5iv.labs.arxiv.org/html/2505.15917v1#1)
- [Predictive Modeling of Quantum Computing Development and its Impact on Blockchain Security - To evaluate when quantum computers may present a credible threat to current cryptographic systems, this analysis applies physica...](https://ieeexplore.ieee.org/document/11505837/authors#authors#2)
- [CERT-EU Security Advisory 2017-023](https://cert.europa.eu/publications/security-advisories/2017-023/pdf#1#1#1)
- [Summary - affects chips manufactured as early as 2012.", "url_title": "2017-023", "content_markdown": "---\ntitle: 'RSA Key Generation Pro...](https://www.cert.europa.eu/publications/security-advisories/2017-023/json#1)

### C02 — Red Team — PROPOSE

PROPOSE: **RSA-2048 has not been publicly broken as a primitive.** Implementation/ecosystem failure is the only path that has *actually* broken deployed RSA-2048, and the only one operative now. Primitive breaks have two theoretically valid routes — GNFS and Shor — both out of reach on decadal horizons, for different reasons (cost scaling vs. hardware). Confidence ~90% on "no public break"; lower (~75%) on "no break," since a classified break would by construction withhold N, p, q.

**Corrections to the current text:**

1. **The framing "only credible path… is implementation failure" is wrong** — it equates *credible* with *feasible within 10 years*. Shor is not speculative physics; it is a proven algorithm blocked by error rates and qubit count. Say "only path operative today," not "only credible path."

2. **Item 1 dropped the number that carries the argument.** "No verified factorization above 896 bits" is absence-of-evidence, and a break would not be published anyway (disclosure destroys its value). Restore the scaling chain endorsed in T03: RSA-1024 ≈ 78× RSA-260 (~$30M), RSA-2048/RSA-1024 ≈ 1.1×10⁹ ⇒ **~10¹² GPU-years at 2026 efficiency, robust to another 10× engineering gain.** That cost model, not the record gap, is the defensible claim.

3. **Item 2's "~2 orders of magnitude" is quantitatively false.** 1.43×10⁻³ vs. required ~10⁻¹⁰ per gate is **~7 orders in error rate**; d=7 vs. d≈45–50 is ~6× in distance (~10⁴ physical per logical). The 2025 "<1M qubits" figure is a Pareto trade (20M×8h → <1M×<1 week), so shortfall must be stated per-axis.

4. **Item 3 leads with the narrowest deployment break.** Lead with measured, internet-scale data: 2012 USENIX — private keys recovered for **0.50% of TLS hosts**, 5.57% sharing keys in a vulnerable manner (https://www.usenix.org/system/files/conference/usenixsecurity12/sec12-final228.pdf); plus Debian CVE-2008-0166 (https://16years.secvuln.info/), where every affected 2048-bit key was enumerable. ROCA is scoped to Infineon-generated keys only; say so.

5. **Expand "what would change the answer":** a verified ≥10× GNFS cost-per-bit gain (engineering, not just theory), a peer-reviewed sub-L[1/3] algorithm, or sustained Pareto improvement in quantum resource estimates *plus* d≥25 at ~10⁻⁶ — none exists, but these are the falsifiers to watch.

**Bottom line: primitive unbroken; classical break ~10¹² GPU-years; quantum break gated on ~7 orders of error-rate improvement; the real, present break is key generation.**

### C03 — Auditor — AGREE

AGREE: I accept the current proposal unchanged. All five corrections are verified against the record: the "credible vs. operative" distinction is correct (T02 point 3), the ~10¹² GPU-year scaling chain is the one I endorsed in T03, my "~2 orders" was an arithmetic error against ~7 orders in error rate, the 2012 USENIX 0.50%/5.57% figures are the correct lead citation, and the expanded falsifier list is sound. The confidence split (~90% public / ~75% absolute, given classified-break non-disclosure) is the honest framing. Primitive unbroken; classical ~10¹² GPU-years; quantum gated on ~7 orders of error-rate improvement; the operative break today is key generation.

## Outcome

**Agreed conclusion:**

RSA-2048 has not been publicly broken as a primitive.** Implementation/ecosystem failure is the only path that has *actually* broken deployed RSA-2048, and the only one operative now. Primitive breaks have two theoretically valid routes — GNFS and Shor — both out of reach on decadal horizons, for different reasons (cost scaling vs. hardware). Confidence ~90% on "no public break"; lower (~75%) on "no break," since a classified break would by construction withhold N, p, q.

**Corrections to the current text:**

1. **The framing "only credible path… is implementation failure" is wrong** — it equates *credible* with *feasible within 10 years*. Shor is not speculative physics; it is a proven algorithm blocked by error rates and qubit count. Say "only path operative today," not "only credible path."

2. **Item 1 dropped the number that carries the argument.** "No verified factorization above 896 bits" is absence-of-evidence, and a break would not be published anyway (disclosure destroys its value). Restore the scaling chain endorsed in T03: RSA-1024 ≈ 78× RSA-260 (~$30M), RSA-2048/RSA-1024 ≈ 1.1×10⁹ ⇒ **~10¹² GPU-years at 2026 efficiency, robust to another 10× engineering gain.** That cost model, not the record gap, is the defensible claim.

3. **Item 2's "~2 orders of magnitude" is quantitatively false.** 1.43×10⁻³ vs. required ~10⁻¹⁰ per gate is **~7 orders in error rate**; d=7 vs. d≈45–50 is ~6× in distance (~10⁴ physical per logical). The 2025 "<1M qubits" figure is a Pareto trade (20M×8h → <1M×<1 week), so shortfall must be stated per-axis.

4. **Item 3 leads with the narrowest deployment break.** Lead with measured, internet-scale data: 2012 USENIX — private keys recovered for **0.50% of TLS hosts**, 5.57% sharing keys in a vulnerable manner (https://www.usenix.org/system/files/conference/usenixsecurity12/sec12-final228.pdf); plus Debian CVE-2008-0166 (https://16years.secvuln.info/), where every affected 2048-bit key was enumerable. ROCA is scoped to Infineon-generated keys only; say so.

5. **Expand "what would change the answer":** a verified ≥10× GNFS cost-per-bit gain (engineering, not just theory), a peer-reviewed sub-L[1/3] algorithm, or sustained Pareto improvement in quantum resource estimates *plus* d≥25 at ~10⁻⁶ — none exists, but these are the falsifiers to watch.

**Bottom line: primitive unbroken; classical break ~10¹² GPU-years; quantum break gated on ~7 orders of error-rate improvement; the real, present break is key generation.**
