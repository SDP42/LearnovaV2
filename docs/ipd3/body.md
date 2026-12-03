# 1. Abstract

Lecture slides are the main study material in most engineering courses, yet many decks in use are dense bullet lists with untitled slides, equations pasted as pictures and nothing that lets a student check understanding. Existing AI tools generate new slides from prompts and paraphrase the teacher's points. This report presents **Learnova**, a web platform that rebuilds an existing lecture deck — a PowerPoint file, a slide PDF, Word notes or a typed topic — into an editable PowerPoint presentation, an interactive web deck and a study pack, while keeping every point of the source. A page-by-page slide reader recovers titles, bullet levels, tables and figures; an explainable Content Decision Engine chooses a visual form for every slide and records the reason; a glyph-measured layout engine guarantees that no word is broken across lines; and every topic slide receives an illustration. Checkpoint quizzes, exact step-by-step explainers and interactive laboratories turn reading into practice. Two original methods support the design: the Pedagogical Slide Fitness (PSF) metric and the CLASS load-optimal segmentation algorithm. On gold sets the engine chose an appropriate visual for 96.8% to 97.4% of slides, rebuilt real decks retained 98–100% of their facts, and the system works with free API keys or completely offline.

**Keywords:** educational technology, presentation redesign, explainable AI, cognitive load, large language models, interactive learning.

# 2. Introduction

## 2.1 Background

Slides have become the backbone of classroom teaching in engineering colleges. A typical course is taught from a set of decks prepared once and refined slowly over several years; the same decks are shared with students and become their primary revision material. When we collected the decks used in three of our own courses — Natural Language Processing, Machine Learning, and Image Processing and Computer Vision — we found the same pattern in almost all of them. Slides carried long bullet lists that read like notes rather than explanations. Important equations, derivations and diagrams had been copied from textbooks as screenshots, so they could not be searched, resized or explained. Many slides had no title, or a title that only repeated the topic name, so a student flipping through the deck could not tell what each slide was supposed to teach. None of the decks contained anything a student could interact with: there were no questions to check understanding, no worked steps that a beginner could follow, and no way to try an algorithm on a different input.

These observations match what educational research has reported for a long time. Cognitive load theory explains that working memory can hold only a few new elements at once, so a slide that presents twelve unconnected bullet points overloads the learner. Mayer's principles of multimedia learning show that people learn better when a picture appears next to the words that explain it, when irrelevant material is removed and when the structure of the material is signalled clearly. Studies of the assertion–evidence approach show that slides with a full-sentence headline supported by a visual are understood and remembered better than slides with a topic title and bullets. The problem, therefore, is not that teachers do not know what a good slide looks like; it is that redesigning hundreds of existing slides by hand is not practical.

## 2.2 Motivation

Two developments made this project timely. First, large language models can now write fluent text, propose titles and even draw simple diagrams, which suggested that much of the redesign work could be automated. Second, the tools that apply these models to presentations — Gamma, Microsoft Copilot in PowerPoint, Gemini in Google Slides and Canva Magic Design — had become widely available. When we tried them on our lecture decks, however, the results were disappointing for teaching. The tools produced attractive slides, but they rewrote the teacher's wording, merged or dropped items from lists, lost the original figures and equations, and offered no way to check what had changed. They also required a paid subscription and a continuous internet connection. For a study aid, a deck that looks better but silently loses the point that will be asked in the examination is worse than the original.

Our motivation was to build a tool that a teacher could trust: one that improves how a deck is presented while guaranteeing that what the deck says is preserved, that explains each of its design decisions, and that adds the interactive elements research recommends — all without depending on paid services.

## 2.3 Objectives

1. **Faithful reading of real lecture material.** Read PowerPoint files, slide PDFs, Word documents and typed topics, and recover the title, bullet levels, tables, figures and picture-only slides of every page.
2. **Explainable visual redesign.** Choose a suitable visual form for every slide using inspectable rules, and record the reason and confidence of every choice so that a teacher can review it.
3. **Content preservation.** Keep all of the source content — no item dropped, no fact invented and no word broken across lines — and measure this on real decks.
4. **Illustration on every slide.** Give every topic slide a relevant picture, preferring the teacher's own figures, and make each illustration available as a page that can be opened from the PowerPoint.
5. **Interactivity.** Add checkpoint quizzes, exact step-by-step solutions for problems and interactive laboratories for difficult topics.
6. **Dependability.** Use AI services where they improve the result and can be checked, and fall back to offline logic whenever a key is missing, rejected or exhausted.

## 2.4 Scope

Learnova handles lecture material written in English for engineering and science subjects. The inputs supported are PowerPoint (.pptx) files, PDF files exported from slide software, Word (.docx) documents, Markdown or plain text, and short typed topics. The outputs are an editable PowerPoint file using native shapes, a self-contained web deck that runs in any modern browser, a study pack (flashcards in CSV and Anki formats, a quiz bank, a cheat sheet and narration notes) and a view-only share link. The system is a decision-support tool for teachers: every slide it produces can be edited, and every automatic decision is shown with its reason. Handwritten notes, scanned textbooks and languages other than English are outside the present scope.

# 3. Literature Review

## 3.1 Automatic Generation of Slides from Documents

Research on generating presentations automatically has mostly treated the task as summarisation of a scientific paper. **PPSGen** (Hu and Wan, IEEE Transactions on Knowledge and Data Engineering, 2015) learned a regression model that scores how important each sentence of a paper is and then used integer linear programming to select sentences and arrange them into slides [1]. The approach produced reasonable slide text, but it is extractive summarisation: content judged less important is left out, and it produces no visuals beyond the bullet text.

**DOC2PPT** (Fu, Wang, McDuff and Song, AAAI, 2022) introduced a hierarchical neural model that summarises each section of a scientific document, selects figures from the paper and predicts a slide layout [2]. DOC2PPT showed that figures and layout can be handled jointly with text, but it requires large training data, its abstractive summaries can change or omit facts, and its input must be a scientific paper rather than an existing deck. **D2S** (Sun et al., NAACL, 2021) treated each slide title as a query, retrieved relevant passages from the paper and summarised them into the slide body [3]; it works only with text and produces no figures, quizzes or interaction. Across these systems the input is a long document and the output is a shorter one; none of them starts from an existing deck, and all of them trade completeness for brevity.

## 3.2 Faithfulness of AI-Generated Text

Work on abstractive summarisation has shown that neural models frequently produce content that is not supported by their input. Maynez, Narayan, Bohnet and McDonald (ACL, 2020) found that a large share of model summaries contained hallucinated content [4]. Ji and colleagues (ACM Computing Surveys, 2023) concluded that hallucination remains an open problem for large language models [5], and Kasneci and colleagues (2023) stressed that unchecked errors are especially harmful for learners, who are not in a position to detect them [6]. These findings motivate a central design choice of Learnova: the teacher's text is kept verbatim, and any text written by a model is accepted only after it has been checked against the slide.

## 3.3 Slide Design and Learning

Cognitive load theory (Sweller, 1988) distinguishes intrinsic load, which comes from the material itself, from extraneous load, which comes from the way the material is presented [7]; Cowan (2001) argued that working memory holds about four chunks at a time [8]. Mayer's principles of multimedia learning translate these findings into design rules: coherence, signalling, spatial contiguity and segmenting [9]. The assertion–evidence approach (Alley et al., 2006; Garner and Alley, 2013) replaces topic titles and bullet lists with a full-sentence headline supported by visual evidence, with better comprehension and retention in controlled studies [10], [11]. Tufte (2003) argued that bullet outlines fragment reasoning and hide the relationships between ideas [12].

## 3.4 Worked Examples and Interactive Visualisation

Sweller and Cooper (1985) showed that students learning algebra benefited more from studying worked examples than from solving the same problems unaided [13]; Atkinson et al. (2000) and Renkl (2014) refined this into principles: each step should be visible on its own and the reason for the step should be stated [14], [15]. In computing education, Hundhausen, Douglas and Stasko (2002) found that algorithm visualisations help learning when students actively engage with them [16]. The PhET simulations [17] and the ICAP framework [18] support the same conclusion: interactive engagement produces better learning than passive viewing.

## 3.5 Automatic Visual Design and Layout

Mackinlay's APT (1986) chose graphical encodings automatically using explicit expressiveness and effectiveness rules [19], and Draco (2019) encoded visualisation design knowledge as inspectable constraints [20]. These works inspired the decision engine of Learnova, which applies explicit rules to sentences rather than to data tables. For text layout, Knuth and Plass (1981) formulated paragraph line breaking as an optimisation over break points solved by dynamic programming [21]; our CLASS algorithm uses the same structure to break a long slide into several slides.

## 3.6 Commercial Presentation Tools and Research Gap

Gamma, Microsoft Copilot in PowerPoint, Gemini in Google Slides and Canva Magic Design generate a deck by asking a language model for an outline and then filling a template. In our trials with lecture material they produced attractive slides from a prompt, but when given an existing deck they rewrote and condensed the content, lost figures and equations that existed only as pictures, added no quizzes, solved examples or laboratories, required a subscription and did not work offline. Table 1 summarises the comparison.

Table: Table 1: Comparison of existing systems with Learnova

| System | Deck as input | Keeps source content | Explains choices | Visuals | Interaction | Offline |
|---|---|---|---|---|---|---|
| PPSGen (2015) | No | No (summary) | No | No | No | Yes |
| DOC2PPT (2022) | No | No (rewrites) | No | Paper figures | No | Yes |
| D2S (2021) | No | No | No | No | No | Yes |
| Gamma / Copilot / Gemini / Canva | Partly | No | No | Stock / generic | No | No |
| **Learnova** | **Yes** | **Yes (verified)** | **Yes** | **Every slide** | **Quizzes, solvers, labs** | **Yes** |

Research systems summarise papers rather than improving lecture decks and trade faithfulness for brevity; commercial tools produce attractive new decks but cannot be checked against the source, ignore picture-only content and provide no interaction. No tool applies the research on learning automatically to the decks teachers already use. Learnova is designed to fill exactly this gap.

# 4. Problem Definition

## 4.1 Problem Statement

Faculty members need a way to turn their existing lecture decks into modern, readable and interactive teaching material without redesigning them by hand and without losing or altering their content. Existing AI presentation tools generate new decks from prompts, are not faithful to the source, ignore picture-only and equation slides, provide no interaction and depend on paid cloud services. The problem addressed by this project is therefore:

> *To design and build a system that takes an existing lecture deck in any common format and rebuilds it as an illustrated, interactive and editable deck that preserves every point of the source, explains its design decisions, and works both with and without AI services.*

## 4.2 Stakeholders

The primary users of Learnova are **faculty members**, who upload their existing decks and present or share the redesigned versions, and **students**, who use the web deck, quizzes, explainers and laboratories to study. Secondary stakeholders are the **department**, which benefits from consistent and accessible course material, and **administrators** of the deployment, who manage accounts and API keys.

## 4.3 Functional Requirements

Table: Table 2: Functional requirements

| ID | Requirement |
|---|---|
| FR1 | The user shall sign in with a mobile number and a one-time password. |
| FR2 | The user shall upload a PPTX, PDF, DOCX, Markdown or text file, or type a topic. |
| FR3 | The system shall convert the input into structured slides with titles, bullet levels, tables and figures. |
| FR4 | The system shall show live progress of each processing stage and allow a running job to be cancelled. |
| FR5 | The system shall choose a visual form for every slide and show the reason for the choice. |
| FR6 | The system shall attach an illustration to every topic slide and publish it as a linked HTML page. |
| FR7 | The system shall add checkpoint quizzes, a glossary, key takeaways and an agenda. |
| FR8 | The system shall produce step-by-step explanations for problems it can solve exactly. |
| FR9 | The system shall attach interactive laboratories to suitable topics. |
| FR10 | The user shall download an editable PPTX file, a web deck and a study pack. |
| FR11 | The user shall create and revoke view-only share links. |
| FR12 | The user shall edit slides, save versions and ask a tutor that answers only from the deck. |

## 4.4 Non-Functional Requirements

Table: Table 3: Non-functional requirements

| Category | Requirement |
|---|---|
| Fidelity | At least 98% of the numeric and named facts of the source shall appear in the output. |
| Layout | No text shall overflow its box and no word shall be broken across lines. |
| Performance | A 36-page deck shall be processed in under 15 seconds without API keys on a laptop. |
| Availability | The system shall complete every deck even when every AI provider fails. |
| Security | Codes shall be stored hashed; requests shall be rate-limited; generated code and SVG shall be sanitised. |
| Usability | The interface shall work on desktops and phones and be installable as an app. |
| Maintainability | Every module shall be covered by automated tests that run without API keys. |

# 5. Novelty of the Proposed Work

## 5.1 Area of Work

Existing research and commercial tools address *slide generation*: they start from a scientific paper or a prompt and produce a new, shorter deck. Learnova addresses a different and practically important area — the *redesign of the lecture decks teachers already use*. Because it starts from the teacher's own deck, the structure, wording, examples and figures remain, and every rebuilt slide can be compared with its source. It also reads real classroom material that research systems ignore: picture-only slides, symbol-font bullets, titles that lost their spaces, repeated logos and untitled slides.

## 5.2 Method

The method is *faithful by construction*. Source text is kept verbatim, and every structural decision is made by an explicit, inspectable rule with a recorded reason. The project contributes original methods:

- a **Content Decision Engine** of 27 detectors that selects one of more than twenty visual families for every slide and stores the reason and alternatives;
- the **Pedagogical Slide Fitness (PSF)** metric, which scores a slide from information efficiency, cognitive load and multimedia coherence;
- **CLASS**, a dynamic program that splits an overloaded slide into the consecutive slides of minimum total cognitive cost;
- a **glyph-measured layout engine** that guarantees that no word is broken across lines;
- **exact step-by-step explainers** that compute every number with symbolic algebra and fractions;
- **auto-generated interactive laboratories**, written by a language model under validation or built from the slide's own structure;
- an **offline-first escalation policy** that calls a language model only when a cheap check finds the rule-based result weak.

## 5.3 Time Required

Redesigning a lecture deck by hand takes a teacher several hours. Learnova rebuilt a 36-page NLP deck in 9.8 seconds and a 216-page deck in 34.4 seconds without API keys on an ordinary laptop. A visual decision takes a median of 0.48 milliseconds per slide and a step-by-step explanation 0.7 milliseconds per problem. With API keys, AI diagrams and laboratories are generated in parallel, which reduced the time for a 36-page deck from 163 to 74 seconds.

## 5.4 Efficiency of the Technique

The engine selected an appropriate visual for 96.8–97.4% of slides on three gold sets, including a blind set written by a team member who had not seen the rules. Rebuilt real decks retained 98–100% of their numeric and named facts, untitled slides across five decks fell from 83 to zero, and no slide was flagged for overflowing or broken text. CLASS was never worse than even splitting and strictly better on 37% of overloaded sections; the solvers answered all 26 problems of a held-out benchmark correctly.

## 5.5 Economy

Learnova runs completely offline at no cost on a laptop with 8 GB of memory, using only open-source libraries. With free API keys it writes better titles, explanations, diagrams and laboratories; when the free quotas are exhausted it finishes the deck with its own logic, so a deck is never blocked by a paid service. A department server would cost less per year than a single paid licence of a commercial AI presentation tool.

Table: Table 4: Novelty of Learnova compared with existing approaches

| Aspect | Existing approaches | Learnova |
|---|---|---|
| Area of work | Generate a new deck from a paper or prompt | Redesign the teacher's existing deck |
| Method | Neural summarisation or template filling | Explicit rules with reasons, PSF, CLASS, exact solvers |
| Time | Hours by hand; minutes with paid tools | 10–35 s offline for 36–216 pages |
| Efficiency | Facts paraphrased or dropped; no audit | 97% visual accuracy, 98–100% fact retention, layout audit |
| Economy | Subscription and internet required | Free and offline; free keys used only when needed |

# 6. Study Design and Methodology

## 6.1 System Architecture

Learnova follows a layered architecture in which the user interface, the web service, the processing pipeline, the AI services and the storage are separate and replaceable (Figure 1). The front end talks only to the REST API, the API starts and monitors jobs, the pipeline converts every input into one intermediate representation, and the builders turn the final slide plan into files.

![Figure 1: System architecture of Learnova](img/architecture.png){width=95%}

The five columns of the architecture are: **inputs** (PowerPoint file, slide PDF, Word notes, typed topic, teacher laboratories); **ingestion** (LibreOffice conversion, the page-by-page slide reader, the OCR decision, repair rules and colour extraction); **engines** (the planner with CLASS, the Content Decision Engine, the layout engine, the exact solvers and the PSF scorer); the **AI service** (the router across Gemini, Groq and NVIDIA with offline fallbacks); and **outputs** (the PowerPoint file, the web deck, the study pack, share links, the presenter console and the tutor).

## 6.2 Data Flow

A generation request passes through the following stages, each reported to the user with live progress:

1. **Convert** — the uploaded file is converted into Markdown with one section per slide and a metadata record per page; PowerPoint files are rendered to PDF by LibreOffice first and cached by file hash.
2. **Review** — the user may inspect the extracted outline before generation.
3. **Plan** — overloaded slides are split with CLASS, very short parts of one topic are merged, and an agenda, key takeaways, a glossary and checkpoint questions are added.
4. **Polish** — titles are cleaned and, with a key, rewritten as assertions; thin slides receive a plain explanation and an example.
5. **Decide** — the decision engine chooses a visual family and builds its data.
6. **Illustrate** — every topic slide receives a picture; diagrams are generated in parallel.
7. **Labs** — laboratories are matched or generated for suitable topics.
8. **Build** — the PowerPoint and web builders write the files, and scores are computed.
9. **Store** — the deck, its versions and its artefacts are saved in the user's library.

## 6.3 Technology Stack

Table: Table 5: Technology stack

| Layer | Technologies | Role |
|---|---|---|
| Front end | React 18, Vite, Tailwind CSS | Single-page application, responsive and installable |
| Web deck | Reveal.js, inline SVG, JavaScript | Interactive presentation with reveals, overlays and labs |
| Back end | Python 3.12, FastAPI, Pydantic | REST API, background jobs, authentication |
| Storage | SQLite, file store, content-hash caches | Users, jobs, decks, versions, artefacts |
| Documents | python-pptx, PyMuPDF, python-docx, LibreOffice | Reading inputs and writing PowerPoint files |
| OCR | Tesseract | Reading picture-only slides |
| AI | Google Gemini (key pool), Groq, NVIDIA NIM | Titles, explanations, diagrams, laboratories |
| Mathematics | SymPy, exact fractions | Step-by-step solvers |
| Quality | pytest, layout audit, gold-set evaluation | Automated tests without API keys |

## 6.4 Database and API Design

The system stores its records in SQLite and its artefacts on disk (Table 6). Artefacts are stored per deck and version, and caches for converted documents, OCR results, model responses, diagrams and laboratories are keyed by content hashes. The web service exposes about seventy endpoints, the most important of which are listed in Table 7.

Table: Table 6: Main database tables

| Table | Key fields | Purpose |
|---|---|---|
| users | id, phone, created_at | One row per signed-in user |
| otp_codes | phone, code_hash, expires_at, attempts | Hashed one-time passwords with expiry and attempt limits |
| sessions | token_hash, user_id, expires_at | Sign-in sessions |
| jobs | id, user_id, status, stage, progress, error | Generation jobs, restart-safe |
| decks | id, user_id, title, version, slide_count, scores | Saved decks with their latest version |
| deck_versions | deck_id, version, note, created_at | Version history for edits and refreshes |
| shares | token, deck_id, user_id, revoked | View-only share links |

Table: Table 7: Main API endpoints

| Group | Endpoints |
|---|---|
| Authentication | POST /api/auth/otp/request, POST /api/auth/otp/verify |
| Jobs | POST /api/jobs, POST /api/jobs/{id}/generate, GET /api/jobs/{id}, GET /api/jobs/{id}/download/{artifact} |
| Library | GET /api/decks, GET /api/decks/{id}/editable, PUT /api/decks/{id}/slides |
| Sharing | POST /api/decks/{id}/shares, GET /api/share/{token} |
| Learning | POST /api/explain, GET /api/labs, GET /api/labs/{id}, GET /api/art/{id}, POST /api/decks/{id}/chat |
| Settings | Provider key management and status endpoints |

## 6.5 Recovering the Structure of a Slide Deck

A deck exported to PDF contains one slide per page, but its structure is implicit: bullets are separate glyphs, nesting is only an indent, tables may be pictures and diagrams are drawings. The reader works on text lines, each with a bounding box $(x_0, y_0, x_1, y_1)$, a font size $s$ and a font name.

**Page furniture.** Course names, author lines and slide numbers repeat on many pages. A line in the top 12% or bottom 14% of a page is treated as furniture when the same normalised text appears in that band on at least

$$m(n) = \max\left(3,\ \lfloor 0.3\,n \rfloor\right)$$

of the $n$ pages. Pictures that repeat on many pages (logos, backgrounds) are removed in the same way.

**Titles.** With $s_b$ the body font size, the largest line $\ell^{*}$ in the top third of a page of height $H$ is accepted as the title when

$$s(\ell^{*}) \ge 1.18\,s_b,$$

or when the line is bold and starts near the top of the page,

$$y_0(\ell^{*}) < 0.2H.$$

**Bullet levels.** The horizontal positions of bullet glyphs are clustered with a tolerance of 9 points into anchors $a_1 < a_2 < \dots < a_K$, and an item that starts at position $x$ receives the level $\ell(x) = \arg\min_k |x - a_k|$. Lines without a glyph are joined to the previous item when they continue an unfinished sentence.

**Glued titles.** Titles written in capitals sometimes lose their spaces ("CONSTRUCTINGTHETABLE"). Such a token $t$ is segmented by dynamic programming over a vocabulary $V$:

$$B(j) = \max_{i<j,\ t_{i:j} \in V}\big(B(i) + (j-i)^2\big)$$

with $B(0)=0$.

**Picture-only slides.** When the largest picture covers at least 45% of the page and the page has at most twelve words of text, the picture is read with Tesseract. Let $N$ be the number of dark pixels on the picture and $N_w$ the number of those that lie inside the boxes of recognised words; the *graphic ratio*

$$\gamma = \frac{N - N_w}{N}$$

is close to zero for a screenshot of text and large for a diagram. The recognised text replaces the picture only when the mean confidence is at least 62, there are at least twelve words and $\gamma \le 0.42$; otherwise the picture is kept as a figure, so a derivation is never replaced by unreadable symbols.

## 6.6 Content Decision Engine

For each slide, 27 detectors are run. A detector returns either nothing or a tuple $(f, v, c, D, r)$: the visual family $f$, a variant $v$, a confidence $c \in [0,1]$, the data $D$ the renderer needs and a reason $r$ in plain words. The candidates are filtered by exclusion rules learned from the gold set — for example, a cycle removes a linear process and a definition removes statistic tiles — and the decision is

$$d^{*} = \arg\max_{d \in X(\mathcal{C})} c_d .$$

The three next-best candidates are kept as alternatives for the slide editor. If no detector fires, the slide is shown as key-point cards that carry every sentence in full, so a visual choice never removes text.

## 6.7 Pedagogical Slide Fitness (PSF)

PSF estimates how suitable a slide is for learning from three components between 0 and 1. **Information efficiency** rewards new concepts without repetition. With $\mathcal{N}(s)$ the concepts on slide $s$ not seen on earlier slides, a rarity weight $\text{idf}(w)$ and the redundancy $\rho(s)$,

$$U(s) = \sum_{w \in \mathcal{N}(s)} \text{idf}(w)$$

$$E(s) = \frac{U(s)}{U(s) + \kappa_e}\,\big(1 - \rho(s)\big).$$

**Cognitive load** combines the number of distinct concepts $k$, relational-cue density $r$, word count $t$, visual elements $v$ and a split-attention indicator $\sigma$:

$$L(s) = \text{sigmoid}\big(w_e \hat{e} + w_t \hat{t} + w_v \hat{v} + w_\sigma \sigma - \theta\big).$$

**Multimedia coherence** $C(s)$ is the mean of four indicators from Mayer's principles: signalling, coherence, non-redundancy and spatial contiguity. The slide score is the weighted geometric product

$$\text{PSF}(s) = E(s)^{\alpha}\,\big(1 - L(s)\big)^{\beta}\,C(s)^{\gamma}$$

with $\alpha + \beta + \gamma = 1$, so that a very high load cannot be compensated by more information. The default parameters are listed in Table 8.

Table: Table 8: PSF and CLASS parameters

| Parameter | Meaning | Value |
|---|---|---|
| $\alpha, \beta, \gamma$ | Weights of $E$, $1-L$ and $C$ | 0.40, 0.42, 0.18 |
| $\kappa_e$ | Half-saturation of new information | 6 |
| $w_e, w_t, w_v, w_\sigma$ | Load weights | 1.10, 1.35, 0.85, 1.60 |
| $\theta$ | Load bias | 2.30 |
| $\lambda$ | Cost of one more slide | 0.35 |
| $\mu$ | Weight of missing information | 0.9 |
| $\nu$ | Overflow penalty | 0.25 |

## 6.8 CLASS: Load-Optimal Slide Segmentation

When a slide has too many points it must be split. CLASS (Cognitive-Load-Aware Slide Segmentation) chooses the split that minimises the total cognitive cost. Given points $b_1, \dots, b_m$, a maximum of $P$ points per slide and a soft target $T$, it minimises

$$J = \sum_{k=1}^{K} \Big[ L(G_k) + \mu\big(1 - E(G_k)\big) + \nu \max\big(0, |G_k| - T\big)^2 \Big] + \lambda K,$$

where $G_k$ is the $k$-th group of consecutive points. The optimum is found by the recurrence

$$F(i) = \min_{\max(0, i-P) \le p < i} \big[ F(p) + \text{cost}(b_{p+1..i}) + \lambda \big]$$

with $F(0) = 0$, in $O(mP)$ time. Every point is placed exactly once, so segmentation never loses content.

## 6.9 Layout Without Broken Words

The most visible defect of generated slides is a word split across two lines. Learnova measures single words character by character from the font metrics,

$$w(u, s) = \kappa\,\frac{s}{72} \sum_{ch \in u} \rho(ch),$$

with a safety factor $\kappa = 1.06$. The font size of a box is the largest size on a half-point grid at which the text fits, never below 11 points for body text, and every paragraph is scaled by

$$\sigma = \max\Big(0.62,\ \min\big(1,\ \min_u W / w(u, s)\big)\Big),$$

which guarantees that the longest word fits on one line. Content that still does not fit moves to a continuation slide.

## 6.10 Illustrations, Explainers, Laboratories and AI Assistance

**Illustrations.** Every topic slide receives a picture, chosen in order: the source's own figure, a diagram written by a language model, or a scene from the offline illustrator. Model diagrams are sanitised (no scripts, external links or style sheets), must contain at least five shapes and render correctly, and are cached and published as HTML pages linked from the PowerPoint picture. A pool of free keys is paced per key, and a key with an exhausted quota is set aside for fifteen minutes.

**Step-by-step explainers.** When a slide contains a problem that can be solved exactly — equations, percentages, statistics, probability, Bayes' rule, calculus, CYK parsing, bigram probabilities, Naive Bayes or Viterbi decoding — the system produces a sequence of steps, each with the working, a plain-language reason and the rule behind it. All arithmetic is exact, so a number shown to a student is never guessed.

**Interactive laboratories.** All laboratories share one bench: preset examples, a live view, an explanation panel with *Step*, *Back* and *Play* controls, and a form for the student's own input. Built-in laboratories cover region growing, region splitting and merging, CYK parsing, Viterbi, the bigram model, Naive Bayes word sense disambiguation and HMM part-of-speech tagging. For other topics a laboratory is generated by the language model (syntax-checked, with no network access) or built from the slide's own structure.

**Grounded AI assistance.** With a key, the model proposes an assertion title, a short explanation for thin slides, an example and key terms, in batches of ten slides. A title must be a full sentence of four to fifteen words that shares a content word with the slide and does not begin with a command; answers that fail are discarded and the rule-based version is kept.

# 7. Results

## 7.1 Evaluation Setup

We evaluated Learnova on two kinds of material. The **gold sets** are slide texts labelled by hand with the set of acceptable visual families: a development set of 38 slides, a held-out set of 32 slides and a blind set of 31 slides written by a team member who had not seen the rules. The **real decks** are lecture decks from our own courses: two machine-learning PowerPoint files (28 and 63 slides), four slide PDFs (36, 44, 95 and 216 pages) and two Word documents of notes. All timings were measured on a laptop.

## 7.2 Visual Decision Accuracy

A slide counts as correct when the chosen family is one of the acceptable families, it is drawn as a real visual and the renderer receives the data it needs (Table 9). Each set had a single miss, in every case a slide for which two families were defensible. The median time for a decision was 0.48 milliseconds.

Table: Table 9: Visual decision accuracy on the gold sets

| Gold set | Slides | Strict accuracy | Drawn as a visual | Families used |
|---|---|---|---|---|
| Development | 38 | 97.4% | 100% | 24 |
| Held-out | 32 | 96.9% | 100% | 21 |
| Blind | 31 | 96.8% | 100% | 21 |

![Figure 2: Visual families chosen over the rebuilt decks](img/fig_families.png){width=60%}

## 7.3 Fidelity, Layout and Speed

Fact retention is the share of facts in the source — numbers with units, years, percentages and capitalised terms — that also appear in the generated deck:

$$R = \frac{|F_{\text{src}} \cap F_{\text{deck}}|}{|F_{\text{src}}|}.$$

Table: Table 10: Rebuilt decks without an API key

| Deck | Source pages | Slides | Time (s) | Fact retention | Slides flagged |
|---|---|---|---|---|---|
| ML: Bias and variance (PPTX) | 28 | 33 | 11.7 | 100% | 6% |
| ML: Linear regression (PPTX) | 63 | 69 | 44.0 | 100% | 7% |
| NLP Module 4 (PDF) | 36 | 47 | 9.8 | 100% | 0% |
| WSD lecture slides (PDF) | 44 | 53 | 14.8 | 98% | 4% |
| NLP Module 5 (PDF) | 95 | 100 | 21.2 | 99% | 3% |
| NLP Syntax analysis (PDF) | 216 | 225 | 34.4 | 100% | 3% |

No slide in any deck was flagged for overflowing text or for a broken word; all flags marked slides that are sparse because their source contained a single short line, which Learnova does not pad with invented content. Run time grows roughly linearly with the length of the deck (Figure 3). With API keys, the same 36-page deck took about 74 seconds; when every key was rejected, it was still completed in 28 seconds because dead keys are switched off at once (Figure 4).

![Figure 3: Time from upload to finished files against source length](img/fig_time.png){width=55%}

![Figure 4: Time for a 36-page deck in different modes](img/fig_modes.png){width=52%}

## 7.4 Before and After

Table 11 compares each source deck with the deck Learnova built from it. Across the five decks, untitled slides fell from 83 to zero; 251 slides were drawn as structured visuals and 190 illustrations were linked to their own pages, while none of the sources had any visual structure, quiz or laboratory.

Table: Table 11: Source decks against rebuilt decks

| Deck | Untitled (source) | Slides with a picture | Visual slides | Quizzes | Lab links | Fact retention |
|---|---|---|---|---|---|---|
| ML: Bias and variance | 14 | 22 → 29 | 22 | 5 | 2 | 100% |
| ML: Linear regression | 36 | 49 → 64 | 45 | 4 | 8 | 100% |
| WSD lecture slides | 1 | 7 → 46 | 52 | 7 | 10 | 98% |
| NLP Module 4 | 0 | 13 → 43 | 43 | 6 | 3 | 100% |
| NLP Module 5 | 32 | 49 → 96 | 89 | 6 | 13 | 99% |

![Figure 5: Structure of the source decks and the rebuilt decks](img/fig_before_after.png){width=90%}

## 7.5 PSF, CLASS and Explainers

Coherence rose on five of six decks, because every slide gains a real title, a takeaway and a picture next to its text. Mean PSF rose clearly on the two longest decks (from 0.37 to 0.49 and from 0.15 to 0.24) but fell on decks where explanations were added to thin slides, because the added words raise the estimated load; calibrating PSF against student ratings is part of future work (Figure 6). For CLASS, all 75 source sections with more than six points were split once with CLASS and once evenly: CLASS had a lower total cost on 28 sections (37%) and an equal cost on the rest, and was never worse (Figure 7). On a held-out benchmark of 26 problems, the solvers detected, classified and answered all of them correctly, and none of 52 ordinary sentences was mistaken for a problem; the median time per problem was 0.7 milliseconds (Figure 8).

![Figure 6: Mean PSF and estimated cognitive load of each source deck and its rebuilt deck](img/fig_psf.png){width=85%}

![Figure 7: Total cost per overloaded section, CLASS against even splitting](img/fig_class.png){width=52%}

![Figure 8: Average explainer length by problem type](img/fig_steps.png){width=55%}

## 7.6 Improvements after Testing on Real Decks

Before the final review we rebuilt the teachers' own decks and inspected every page as a panel member would. Each problem found was fixed in the code with a regression test where possible (Table 12). On nine inputs never seen during development, all nine built (482 slides in 89 seconds) and the layout audit flagged 2.3% of slides after these changes.

Table: Table 12: Problems found on real decks and how they were fixed

| Problem seen on the rebuilt deck | Change made | Effect |
|---|---|---|
| OCR scraps of pictures appeared as numbered points | Figure text kept beside the slide and used only as a hint | No OCR debris on the test decks |
| Build-up slides repeated three times | A page contained in the next page with the same title is dropped | One complete slide |
| Algorithms and equations split into cards | New ALGORITHM visual with numbered, indented lines | Pseudocode reads top to bottom |
| Equations shown as plain text ("x^2") | Parsed and written as Office Math and MathML | Equations look as in Word |
| Long decks had a quiz only every nine slides | A checkpoint every four content slides | Practice every few minutes |
| Procedures with decisions drawn as chevrons | FLOWCHART visual with decision diamonds and loops | Branches and loops visible |
| Code from notebook PDFs shown as paragraphs | Editor panel with line numbers and syntax colours | Code reads like code |

# 8. Demonstration of Project: 100% Implementation

This section shows the working system for each objective of Section 2.3. Every screenshot is taken from the implemented application or from a deck it produced, and the explanation of each outcome is given below its screenshot.

## 8.1 Objective 1: Faithful Reading of Real Lecture Material

![Figure 9: An original lecture slide given to Learnova as input](img/pair1_before.png){width=62%}

**Outcome.** The input is a slide from a real machine-learning lecture deck: it has no title, only two bullet groups with sub-points on a decorative template, the kind of slide described in Section 2.1. Learnova reads such decks page by page — PowerPoint files are converted to PDF and read with the same reader — recovering the title, the bullet levels, the figure and any picture-only content. Page furniture such as course names and slide numbers is removed, and a figure that cannot be read reliably by OCR is kept as a picture rather than replaced by garbled text.

## 8.2 Objective 2: Explainable Visual Redesign

![Figure 10: Preview page showing every slide, the visual chosen and the reason](img/app-preview.jpg){width=80%}

**Outcome.** The Preview page lists every slide of a generated deck with the visual family chosen for it (for example *flow*, *cards* or *tiles*). The inspector on the right shows the visual, the transition and its reason, the summarisation mode, the number of progressive-reveal steps and the estimated speaking time. A teacher can therefore see why each slide looks the way it does and change it in the editor.

## 8.3 Objective 3: Content Preservation

![Figure 11: The same slide rebuilt by Learnova](img/pair1_after.png){width=72%}

**Outcome.** The rebuilt slide carries a full-sentence assertion title, the complete text of the source, a figure beside its explanation and the key terms of the slide. No point of the original is dropped; the layout engine sized every box so that nothing overflows and no word is broken. Across six real decks, 98–100% of the facts of the source appeared in the rebuilt deck (Table 10).

## 8.4 Objective 4: Illustration on Every Slide

![Figure 12: Interactive web deck with an AI-drawn diagram beside the slide content](img/web_deck.png){width=80%}

**Outcome.** In the web deck every topic slide is illustrated. Here a diagram written by the language model for this slide sits beside the content; it uses the slide's own terms and the deck's colours. Each illustration is also published as its own HTML page, and the picture in the PowerPoint links to that page.

![Figure 13: Diagrams written by the language model for four different slides](img/art_sheet.png){width=80%}

**Outcome.** Diagrams generated for four different slides show that each illustration is specific to the content of its slide — a process, a comparison, labelled parts — rather than a generic stock picture. Every diagram passed sanitisation and a render check before use.

![Figure 14: Haber process diagram with numbered parts revealed in teaching order](img/haber_diagram.png){width=50%}

**Outcome.** For slides whose idea needs a real drawing, the diagram is organised into numbered parts. The linked page steps through the parts in teaching order — gas sources, compressor at 200 atmospheres, reactor with its iron catalyst, condenser and recycle loop — so the student explores the figure instead of looking at a static picture.

## 8.5 Objective 5: Interactivity

![Figure 15: Solve page: a problem explained step by step](img/app-solve.jpg){width=78%}

**Outcome.** On the Solve page a user types a problem and receives a step-by-step explanation. Each step shows the working with the changed part highlighted and a plain-language reason; *Next step*, *Play* and *Show all* controls let the student go at their own pace, and the page can be downloaded and added to any deck.

![Figure 16: Viterbi explainer with every value computed exactly](img/explainer-viterbi.png){width=72%}

**Outcome.** The Viterbi explainer is generated for a slide on hidden Markov models. Every probability in the trellis is computed exactly and every step is explained, so a beginner can follow how the most likely state sequence is found.

![Figure 17: Region Splitting and Merging laboratory on the shared laboratory bench](img/lab_split.png){width=80%}

**Outcome.** Interactive laboratories let a student run an algorithm on presets or on their own input. The Region Splitting and Merging laboratory shows the image grid, the current region and the decision taken at each step, with *Step*, *Back* and *Play* controls. Laboratories open over the slide in the web deck and from a clickable button in the PowerPoint.

![Figure 18: A rebuilt slide with structured cards, an AI diagram, a quiz and a laboratory link](img/pair3_after.png){width=72%}

**Outcome.** A complete rebuilt slide combines the interactive elements: the content as structured cards, an illustration, a checkpoint question and a link to the laboratory for the topic. Checkpoint quizzes appear every four content slides.

## 8.6 Objective 6: Dependability, With and Without AI Keys

![Figure 19: Learnova on a phone: landing page and application home](img/mobile-landing.jpg){width=34%}

**Outcome.** The application works on desktops and phones and can be installed as a progressive web app; on phones it switches to a dedicated layout with a bottom tab bar.

![Figure 20: Application home on a phone, where a topic is typed or a file is dropped](img/mobile-home.jpg){width=34%}

**Outcome.** The home screen accepts a typed topic or an uploaded file, with options for audience, detail, tone and design. Every deck is produced whether or not AI keys are available: with free keys the system adds assertion titles, explanations, diagrams and AI-written laboratories, and when keys are missing, rejected or exhausted the rule-based logic completes the deck (Figure 4), so a class is never blocked by an external service.

# 9. Conclusion and Future Scope

## 9.1 Conclusion

Learnova shows that the decks teachers already use can be turned into clear, illustrated and interactive lessons automatically without losing what they say. By treating the source content as fixed and making every structural decision with an explicit rule, the system kept 98–100% of the facts of real course decks, removed every untitled slide, chose an appropriate visual for about 97% of slides and never broke a word across lines. Language models are used only where their output can be checked — titles, explanations, diagrams and laboratories — and the system continues to work when every key is exhausted. The PSF metric and the CLASS segmentation algorithm connect the design of the system to research on cognitive load and multimedia learning. The work has been written up as two research papers, one in IEEE conference format and one in Springer LNCS format.

## 9.2 Limitations

The decision engine covers the structures for which detectors have been written; slides whose meaning lies mainly in a picture still depend on the original figure. OCR of photographed equations is unreliable, which is why such pictures are kept rather than transcribed. Without an API key, slides that are thin in the source remain thin, because the system does not invent content. PSF's weights are taken from the literature and have not yet been calibrated against student judgements.

## 9.3 Future Scope

1. A classroom study to measure the effect of the redesigned decks on learning, and calibration of PSF against student ratings.
2. Narrated video export of every deck using text-to-speech and the generated speaker notes.
3. More built-in laboratories for machine learning and image processing, and a library where teachers share laboratories.
4. A teacher review mode in which each AI suggestion is accepted or rejected slide by slide.
5. Decks in Hindi and regional languages, and integration with Moodle and Google Classroom.
6. Deployment as a department service with persistent storage, LibreOffice and Tesseract on a server.

# 10. References

[1] Y. Hu and X. Wan, "PPSGen: Learning-based presentation slides generation for academic papers," *IEEE Transactions on Knowledge and Data Engineering*, vol. 27, no. 4, pp. 1085–1097, 2015.

[2] T.-J. Fu, W. Y. Wang, D. McDuff and Y. Song, "DOC2PPT: Automatic presentation slides generation from scientific documents," in *Proc. AAAI Conference on Artificial Intelligence*, vol. 36, pp. 634–642, 2022.

[3] E. Sun, Y. Hou, D. Wang, Y. Zhang and N. X. R. Wang, "D2S: Document-to-slide generation via query-based text summarization," in *Proc. NAACL*, pp. 1405–1418, 2021.

[4] J. Maynez, S. Narayan, B. Bohnet and R. McDonald, "On faithfulness and factuality in abstractive summarization," in *Proc. ACL*, pp. 1906–1919, 2020.

[5] Z. Ji et al., "Survey of hallucination in natural language generation," *ACM Computing Surveys*, vol. 55, no. 12, pp. 1–38, 2023.

[6] E. Kasneci et al., "ChatGPT for good? On opportunities and challenges of large language models for education," *Learning and Individual Differences*, vol. 103, 102274, 2023.

[7] J. Sweller, "Cognitive load during problem solving: Effects on learning," *Cognitive Science*, vol. 12, no. 2, pp. 257–285, 1988.

[8] N. Cowan, "The magical number 4 in short-term memory," *Behavioral and Brain Sciences*, vol. 24, no. 1, pp. 87–114, 2001.

[9] R. E. Mayer, *Multimedia Learning*, 2nd ed. Cambridge University Press, 2009.

[10] M. Alley, M. Schreiber, K. Ramsdell and J. Muffo, "How the design of headlines in presentation slides affects audience retention," *Technical Communication*, vol. 53, no. 2, pp. 225–234, 2006.

[11] J. K. Garner and M. P. Alley, "How the design of presentation slides affects audience comprehension: A case for the assertion–evidence approach," *International Journal of Engineering Education*, vol. 29, no. 6, pp. 1564–1579, 2013.

[12] E. R. Tufte, *The Cognitive Style of PowerPoint*. Graphics Press, 2003.

[13] J. Sweller and G. A. Cooper, "The use of worked examples as a substitute for problem solving in learning algebra," *Cognition and Instruction*, vol. 2, no. 1, pp. 59–89, 1985.

[14] R. K. Atkinson, S. J. Derry, A. Renkl and D. Wortham, "Learning from examples: Instructional principles from the worked examples research," *Review of Educational Research*, vol. 70, no. 2, pp. 181–214, 2000.

[15] A. Renkl, "Toward an instructionally oriented theory of example-based learning," *Cognitive Science*, vol. 38, no. 1, pp. 1–37, 2014.

[16] C. D. Hundhausen, S. A. Douglas and J. T. Stasko, "A meta-study of algorithm visualization effectiveness," *Journal of Visual Languages and Computing*, vol. 13, no. 3, pp. 259–290, 2002.

[17] C. E. Wieman, W. K. Adams and K. K. Perkins, "PhET: Simulations that enhance learning," *Science*, vol. 322, no. 5902, pp. 682–683, 2008.

[18] M. T. H. Chi and R. Wylie, "The ICAP framework: Linking cognitive engagement to active learning outcomes," *Educational Psychologist*, vol. 49, no. 4, pp. 219–243, 2014.

[19] J. Mackinlay, "Automating the design of graphical presentations of relational information," *ACM Transactions on Graphics*, vol. 5, no. 2, pp. 110–141, 1986.

[20] D. Moritz et al., "Formalizing visualization design knowledge as constraints: Actionable and extensible models in Draco," *IEEE Transactions on Visualization and Computer Graphics*, vol. 25, no. 1, pp. 438–448, 2019.

[21] D. E. Knuth and M. F. Plass, "Breaking paragraphs into lines," *Software: Practice and Experience*, vol. 11, no. 11, pp. 1119–1184, 1981.

[22] R. Smith, "An overview of the Tesseract OCR engine," in *Proc. ICDAR*, pp. 629–633, 2007.

[23] A. Meurer et al., "SymPy: Symbolic computing in Python," *PeerJ Computer Science*, vol. 3, e103, 2017.

# 11. Appendix

## a. Plagiarism Report

The plagiarism report of this document, generated with the plagiarism-checking tool prescribed by the department, is attached on the following page. The similarity index must be below 10%.

<!--PAGEBREAK-->

PLAGIARISM-PLACEHOLDER

<!--PAGEBREAK-->

## b. Technical Paper

The technical paper prepared from this work in IEEE conference format, "Learnova", is reproduced on the following pages. A second version in Springer LNCS format has also been prepared.

IEEE-PAGES

## c. Supporting Documents

The project was carried out from September 2025 to the present in the phases listed in Table 13. The monthly IPD diary, signed by the mentor every month, is reproduced after the table as the record of work.

Table: Table 13: Project timeline

| Period | Phase | Main work |
|---|---|---|
| Sep 2025 | Problem selection | Group formation, problem analysis, concept note, plan |
| Oct–Dec 2025 | Research and design | Literature survey, competitor study, requirements, architecture, UI plan |
| Jan–Mar 2026 | Prototype V1 | Parsing, AI rewriting, engagement score, quiz generation, Streamlit demo |
| Apr–Jul 2026 | Learnova V2 | FastAPI and React platform, decision engine, builders, accounts, library, tutor |
| Aug–Nov 2026 | Real decks and research | Slide reader and OCR, illustrations, explainers, laboratories, AI key pool, papers, review |

DIARY-PAGES
