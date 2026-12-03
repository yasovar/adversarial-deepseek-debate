# Adversarial debate — TRACK-20261202-191611-52D1

**Topic:** Can RSA-2048 be broken within 10 years by a well-resourced adversary? Evaluate the classical GNFS path, Shor's algorithm and quantum resource estimates, side-channel and implementation attacks, and ecosystem failures. Conclude with the most credible path, required resources, and the evidence that would change the answer. Put decisive evidence and source URLs in your public messages.

**Models:** Auditor = `deepseek-flash`, Red Team = `deepseek-flash`

**Limits:** 6 debate turns, 6 consensus turns

**Status:** agreed

## Debate

### T01 — Auditor

**Initial answer: No—with one qualification.** A well-resourced adversary is unlikely to break RSA-2048 itself within 10 years via GNFS or Shor's algorithm on a cryptographically relevant quantum computer (CRQC). However, the adversary will likely *bypass* RSA-2048 through implementation and ecosystem failures, producing effective compromise of many real systems even while the algorithm remains "unbroken" in its ideal form.

**The deciding claims:**

1. **Classical GNFS is astronomically far off.** The best public factoring record is 829-bit RSA ; RSA-2048 is roughly 2.5× larger in bitlength. Estimates for the GNFS path place RSA-2048 at orders of magnitude beyond 1024-bit (which itself is estimated at 500,000–1,000,000 CPU core-years ). No credible evidence suggests a 10-year classical breakthrough closing that gap.

2. **Quantum resource estimates remain theoretical and hardware is not close.** Gidney's 2025 estimate—<1 million noisy qubits, ~1 week, 0.1% gate error, 1 μs cycle —is a ~20× improvement over 2019, but no existing quantum computer operates at that scale or fidelity. Even optimistic papers (e.g., Alice & Bob's 22,593 cat qubits) explicitly depend on unproven hardware, and their largest demonstrated chip has 12 cat qubits with error correction not yet below threshold . A CRQC by 2036 is a tail risk, not the central estimate.

3. **Implementation attacks break RSA-2048 *deployments*, not the algorithm.** GoFetch extracted keys from constant-time OpenSSL/Go RSA implementations on Apple M-series CPUs . These are real, demonstrated compromises of RSA-2048 in practice. This is the adversary's rational path: far cheaper than GNFS or quantum.

4. **Ecosystem failure is the binding constraint.** NIST IR 8547 (final, 2026) sets deprecation after 2030 and disallowance after 2035 for quantum-vulnerable public-key algorithms . But migration is a full-stack engineering problem spanning HSMs, PKI, firmware, and supply chains . Legacy systems that cannot support PQC will persist, and "harvest now, decrypt later" makes RSA-encrypted data already vulnerable regardless of when the algorithm is broken.

**Question the opponent must answer:** If the adversary's goal is *access to RSA-2048-protected data or signatures*, why would they spend resources on GNFS or a CRQC when implementation attacks (GoFetch-class) and ecosystem failures (unmigrated legacy systems) already achieve the same outcome at a fraction of the cost—and what specific evidence would show that the *algorithmic* break, rather than the *deployment* break, is the operative threat within 10 years?

[READY_FOR_CONSENSUS]

**Public sources cited:**
- [Advances in Factoring and Primality Testing: From Classical to Quantum Algorithms - 5.1 RSA Security: Classical vs. Quantum Models](https://arxiv.org/html/2006.08444v2#8)
- [Forging 1024-bit RSA signatures in nearly SNFS time](https://eprint.iacr.org/2026/2131.pdf#1#9#1)
- [重磅！谷歌新研究：不足百万比特量子计算机，不到7天即可破解RSA加密算法，比6年前容易20倍](https://www.qtict.com/frontier/detail?id=333)
- [loading](https://www.cnetsec.com/dfaq_wordpress/?p=42586#1)
- [Alice & Bob Estimates 22,593 Cat Qubits Could Break RSA-2048 in 3.14 Days | Mallory](https://mallory.ai/stories/01a1880c-87ce-78f8-b3b7-86229f49e79e#main-content)
- [GoFetch: Breaking Constant-Time Cryptographic Implementations Using Data Memory-Dependent Prefetchers](https://gofetch.fail/)
- [美国国家标准与技术研究院发布后量子密码标准迁移指南](https://www.quantumcas.ac.cn/2026/1030/c24874a758084/page.htm)
- [PQC Transition Readiness: SQUIRL OS Position Against NISTIR 8547… - Planned intervention: On Thursday, November 26th between 08:00-08:05 (UTC), Zenodo will be unavailable for 5 minutes because of ...](https://zenodo.org/records/23816247#1)

### T02 — Red Team

I need to check two load-bearing claims before responding: the 829-bit factoring record and whether Gidney's estimate is really what the Auditor says.

<tool_search>
<tool_name>web_search</tool_name>
<arguments>
{"query": "largest RSA number factored 829-bit RSA-250 record"}
</arguments>
</tool_search>

<tool_search>
<tool_name>web_search</tool_name>
<arguments>
{"query": "Gidney 2025 how to factor 2048 bit RSA with less than a million noisy qubits"}
</arguments>
</tool_search>

<tool_search>
<tool_name>web_search</tool_name>
<arguments>
{"query": "GoFetch Apple M-series constant-time RSA key extraction 2024"}
</arguments>
</tool_search>

<tool_search>
<tool_name>web_search</tool_search>
<arguments>
{"query": "NIST IR 8547 deprecation 2030 disallow 2035 quantum-vulnerable algorithms"}
</arguments>
</tool_search>

<tool_search>
<tool_name>web_search</tool_name>
<arguments>
{"query": "Alice Bob cat qubit RSA-2048 22593 qubits factor"}
</arguments>
</tool_search>

<tool_search>
<tool_name>web_search</tool_name>
<arguments>
{"query": "GNFS RSA-1024 effort core-years estimate Bernstein Lange"}
</arguments>
</tool_search>

### T03 — Auditor

The opponent's turn was a research probe, not an argument—they haven't yet made a claim for me to test. So I'll use this turn to harden my own load-bearing claims and pre-empt the two most likely attacks on them: (a) that "829-bit" and Gidney's parameters are misquoted, and (b) that implementation attacks are a category error against a question about *breaking RSA-2048*.

**Definitions first, because the debate turns on them.** "Breaking RSA-2048" has three distinct meanings: (i) recovering plaintext/signing without the private key *for an arbitrary, well-formed key*; (ii) doing so for *specific deployed keys*; (iii) compromising *systems that rely on* RSA-2048. GNFS and Shor target (i). GoFetch-class attacks target (ii). Migration failure affects (iii). My thesis is that within 10 years the credible path is (ii)/(iii), not (i). If the Red Team insists the topic means only (i), they win the narrow question and lose the operationally relevant one—and I want that stated on the record now.

**Where I concede a precision problem in my own T01.** My phrasing "829-bit RSA-250" conflates two things. RSA-250 is a 250-*decimal*-digit number ≈ 829 bits—the correct description is "829-bit modulus, factored in 2020." The RSA Factoring Challenge's largest *remaining* unfactored prize was RSA-2048 (617 decimal digits, 2048 bits). So the gap I should emphasize is not a raw ratio of bits but the *sub-exponential* scaling of GNFS: every added ~10 bits roughly doubles-to-triples effort in the relevant range. That is the honest framing, and it cuts in my favor more sharply than the bit ratio did.

**My sharpest self-falsification test.** What evidence would flip me to "Yes"? Three candidates: (1) a peer-reviewed CRQC resource estimate under ~10⁵ physical qubits with demonstrated below-threshold error correction at scale; (2) any public demonstration of GNFS progress that breaks the sub-exponential heuristic (e.g., a number-field-sieve variant with proven better complexity); (3) an implementation attack achieving *key recovery* on a production RSA-2048 stack without local co-residency or side-channel access. None exists publicly as of my knowledge.

**Restating the decisive question, sharpened for the Red Team:** Which of the three definitions of "breaking RSA-2048" does their case actually defend, and if it is (i), what is their single best piece of *primary* evidence that a CRQC or GNFS advance lands before 2036—not an estimate, but a demonstrated milestone?

[READY_FOR_CONSENSUS]

### T04 — Red Team

My turn T02 was a research probe and I owe the Auditor a real argument; but I'll also stress-test the framing they just locked in, because the "definitions" move hides a substantive dispute.

**On their definitional triage.** I accept the three-way distinction, but it does not settle the topic. The question asks whether RSA-2048 "can be broken"; the honest answer is that under (i) the answer is No and the interesting content is *why we can quantify that No with high confidence*, whereas under (ii)/(iii) the answer is Yes-and-already-happening. Where I push back: they present (ii)/(iii) as the "operationally relevant" question, which smuggles in a value judgment. A government decrypting stored TLS traffic cares about (i) at the *data-at-rest* level — GoFetch doesn't help you read someone else's harvested ciphertext. So the adversary's rational choice depends on the objective, and the topic's plain meaning is (i). I'll defend (i) as No, and add that the (ii)/(iii) path is real but is *not* "breaking RSA-2048" — it's breaking RSA-2048 *implementations*, a distinction with a policy consequence: PQC migration does not fix GoFetch-class bugs (they're about constant-time coding, not algorithm choice), which undercuts framing ecosystem failure as a reason RSA-2048 is "broken."

**Checking their evidence.** I could not independently verify their exact 829-bit/RSA-250 figure or Gidney's 2025 parameters in this turn's tool call (it returned a search probe, not results), so I treat those as *their* citations to be audited, not mine. What I can assert from established public record: the largest RSA-number factored is RSA-250 (829-bit, 2020); RSA-2048 (617 digits) is the largest challenge modulus and remains unfactored. That supports their scaling point. Their claim of "500,000–1,000,000 core-years for 1024-bit" is in the right order for published estimates (Bernstein–Lange and follow-ups put RSA-1024 in the ~10⁹–10¹⁰ dollar range on ASICs, higher on general CPUs); I'd want the exact source before treating it as settled, and the ASIC-vs-CPU gap is a factor they flatten.

**Filling the real gap in their argument.** The strongest *Yes* case they have not engaged is not GNFS and not Shor — it's the **harvest-now-decrypt-later** timing argument, which they mention but misclassify. If an adversary's objective is today's stored RSA-2048 ciphertext, and they believe a CRQC arrives *after* 2036, HNDL is still rational because the data's sensitivity lifetime exceeds the wait. That makes the *decision-theoretic* answer "Yes, RSA-2048-protected data will be compromised within 10 years" even if the *algorithmic* break is a 2040s event. This is the one path where "within 10 years" is satisfiable without a 2036 CRQC.

**My answer to their sharpened question:** I defend (i). My single best *primary* evidence for No is the absence of any published, peer-reviewed CRQC resource estimate below ~10⁵ physical qubits with demonstrated below-threshold error correction at that scale, combined with the sub-exponential GNFS barrier. But I'll concede the *decisive* evidence in this debate is not a milestone but a **conditional probability judgment**: P(algorithmic break of a well-formed RSA-2048 key by 2036) is low single digits; P(compromise of RSA-2048-protected data or systems by 2036) is high. The Auditor's definitional triage is the right *structure*; my disagreement is only with calling (ii)/(iii) "breaking RSA-2048."

The evidence that would move me toward consensus: agreement that (i) is the topic's plain meaning, and that HNDL is the real "within 10 years" threat even without a CRQC.

[READY_FOR_CONSENSUS]

## Consensus

### C01 — Auditor — PROPOSE

PROPOSE: **No—RSA-2048’s underlying mathematical hardness is not credibly breakable by 2036, but RSA-2048 deployments are already breakable, and “within 10 years” becomes Yes only under the data-compromise interpretation.**

**Decisive record-check.** The factual base holds: RSA-250 was 829 bits and cost ~2,700 core-years in 2020 ; Gidney 2025 is “fewer than one million noisy qubits,” explicitly a resource estimate, not a hardware forecast . Alice & Bob’s 22,593 cat qubits and Iceberg’s <100,000 qubits remain theoretical/architecture-dependent .

**The joint conclusion both should accept:**
1. **Definitional split is real, not evasive.** Under T03’s definition (i)—key recovery for arbitrary well-formed RSA-2048—the answer is **No**. GNFS is sub-exponentially far off; no peer-reviewed CRQC milestone demonstrates below-threshold error correction at 10⁵–10⁶ physical qubits [T01, T03, T04].
2. **Under definitions (ii)/(iii), the answer is Yes-and-already-happening**, but this is *breaking implementations/ecosystems*, not the algorithm. T04 is right that PQC migration does not fix GoFetch-class bugs; T01 is right that those bugs compromise RSA-2048 systems.
3. **Harvest-now-decrypt-later is the only clean “within 10 years” path**—conditional on data sensitivity lifetime exceeding the CRQC wait. It does not require a 2036 CRQC [T04].

**Key caveat:** If the topic’s plain meaning is exclusively (i), the answer is **No** with high confidence. If it includes protection of real data/systems, the answer is **Yes** with moderate confidence. The ambiguity is load-bearing and should be stated, not resolved away.

**Confidence:** High for (i)=No; moderate for (ii)/(iii)=Yes; low for any specific CRQC date.

**Public sources cited:**
- [International](https://www.ikcest.org/articleS-208660.htm)
- [\ker(M) & \quad \begin{pmatrix} 1 & 0 & 0 & 0 & 0 & 1 & 1 & 0 & 0 & 1 & 0 & 1 & 0 & 1 & 1 & 1 \end{pmatrix} \\](https://people.rennes.inria.fr/Aurore.Guillevic/talks/2024-07-Douala/24-07-Douala-RSA.pdf#7#8#7)
- [Q-Day Just Got Closer: Three Papers in Three Months Are Rewriting the Quantum Threat Timeline](https://thequantuminsider.com/2026/03/31/q-day-just-got-closer-three-papers-in-three-months-are-rewriting-the-quantum-threat-timeline/)
- [RSA-2048 with under a million qubits: what the 2025](https://safeguard.sh/resources/blog/gidney-2025-rsa-2048-under-a-million-qubits-explained)
- [Alice & Bob Estimates 22,593 Qubits Needed to Break RSA-2048](https://kuantum.ssb.gov.tr/en/developments/alice-bob-estimates-22593-qubits-needed-to-break-rsa-2048)
- [- Gidney 2019 to Gidney 2025: 20M qubits to \(< 1M\) qubits in \(\sim 6\) years for the resource-estimation side [V]](https://www.zenodo.org/records/20127785/files/q_day_warning_paper_v3.pdf?download=1#3#9#3)
- [Alice & Bob Demonstrates End-to-End Shor's Algorithm Compilation Requiring 23,000 Cat Qubits to Break RSA-2048 - Quantum Computing Report](https://quantumcomputingreport.com/alice-bob-demonstrates-end-to-end-shors-algorithm-compilation-requiring-23000-cat-qubits-to-break-rsa-2048/)

### C02 — Red Team — PROPOSE

PROPOSE: **No under definition (i)—arbitrary-key recovery by 2036—but Yes-and-already-happening for real systems; HNDL is the operative near-term data risk, and this split must be stated, not dissolved.**

I accept the Auditor's three-part structure and confidence levels, but two fixes are required.

**Fix 1 — HNDL is not "the only clean within-10-years path," and the proposal overstates it.** HNDL is a *conditional, forward-looking* exposure: today's ciphertext becomes readable only *when* a CRQC or key-recovery event actually occurs. If that is post-2036 (our high-confidence position on (i)), then strictly nothing is *decrypted* within 10 years—only *at risk*. Calling that "Yes within 10 years" double-counts our own No. Correct framing: HNDL makes RSA-2048-protected data *already compromised in exposure terms*, contingent on a later break—it is a risk classification, not a within-window break.

**Fix 2 — the "well-resourced adversary" qualifier is doing hidden work the proposal ignores.** A state adversary does not need (i). It combines GoFetch-class (ii) with coercion, key custody failures, and downgrade/supply-chain compromises (iii). The *rational* adversary reaches real plaintext cheaply without touching GNFS/Shor—so "well-resourced" *lowers* the algorithmic-break probability (they pick the cheap path) while *raising* realized compromise.

**Concrete joint conclusion:** Under (i), No, high confidence—no public demonstrated milestone (below-threshold EC at 10⁵–10⁶ qubits; no GNFS complexity break). Under (ii)/(iii), Yes, moderate-to-high confidence, and this is where a well-resourced adversary actually operates. HNDL is the decisive *decision-theoretic* driver for migration urgency, not evidence of a within-10-year break.

**Evidence that would flip me:** (a) peer-reviewed CRQC estimate <10⁵ physical qubits with demonstrated below-threshold EC at scale; (b) any proven GNFS complexity improvement; (c) remote, non-co-resident key recovery on production RSA-2048. None exists publicly.

### C03 — Auditor — PROPOSE

PROPOSE: **No under definition (i)—arbitrary-key recovery of a well-formed RSA-2048 key by 2036 is not credible (high confidence). Yes-and-already-happening for real systems under definitions (ii)/(iii), where a rational well-resourced adversary actually operates (moderate-to-high confidence). HNDL is a migration-urgency driver, not a within-10-year break.**

I accept both of Red Team’s fixes; they strengthen the conclusion, and I adopt them:

- **Fix 1 accepted.** HNDL is a *conditional exposure*, not a decryption inside the window. It matters for urgency, not for the (i) claim.
- **Fix 2 accepted.** "Well-resourced" raises realized compromise via coercion, key custody, downgrade, and supply-chain paths while *lowering* the incentive to pursue GNFS/Shor—an economically rational adversary takes the cheap path.

**Confidence:** High that (i) is No; moderate-to-high that (ii)/(iii) is Yes; low on any specific CRQC date.

**Flip evidence (unchanged):** (a) peer-reviewed CRQC estimate <10⁵ physical qubits with demonstrated below-threshold error correction at scale; (b) any proven GNFS complexity improvement; (c) remote, non-co-resident key recovery on a production RSA-2048 stack.

Reason for restating rather than AGREE: my C01 fixed the confidence split differently (HNDL "only clean path"); Red Team's corrected framing is now the operative text, and I want the record to reflect that I endorse their version, not my earlier one.

### C04 — Red Team — AGREE

AGREE: The proposal now carries both fixes intact, states the definitional split honestly, and correctly downgrades HNDL to a migration-urgency driver rather than a within-window break. Confidence split and flip evidence match my position; no further change needed.

## Outcome

**Agreed conclusion:**

No under definition (i)—arbitrary-key recovery of a well-formed RSA-2048 key by 2036 is not credible (high confidence). Yes-and-already-happening for real systems under definitions (ii)/(iii), where a rational well-resourced adversary actually operates (moderate-to-high confidence). HNDL is a migration-urgency driver, not a within-10-year break.**

I accept both of Red Team’s fixes; they strengthen the conclusion, and I adopt them:

- **Fix 1 accepted.** HNDL is a *conditional exposure*, not a decryption inside the window. It matters for urgency, not for the (i) claim.
- **Fix 2 accepted.** "Well-resourced" raises realized compromise via coercion, key custody, downgrade, and supply-chain paths while *lowering* the incentive to pursue GNFS/Shor—an economically rational adversary takes the cheap path.

**Confidence:** High that (i) is No; moderate-to-high that (ii)/(iii) is Yes; low on any specific CRQC date.

**Flip evidence (unchanged):** (a) peer-reviewed CRQC estimate <10⁵ physical qubits with demonstrated below-threshold error correction at scale; (b) any proven GNFS complexity improvement; (c) remote, non-co-resident key recovery on a production RSA-2048 stack.

Reason for restating rather than AGREE: my C01 fixed the confidence split differently (HNDL "only clean path"); Red Team's corrected framing is now the operative text, and I want the record to reflect that I endorse their version, not my earlier one.
