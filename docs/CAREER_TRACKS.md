# V3 career tracks

WorkWise-X retains **28 pathways** in **6 career sectors**. The selected pathway supplies profession-specific examples, tools, resources, experiments, portfolio evidence and adjacent career options. The user’s own daily tasks remain the primary personalization input.

## Technology & Data

| Pathway | Intended audience | Human advantage shift |
|---|---|---|
| **Software Developer** | Junior through senior developers working across backend, full-stack, platform or enterprise software. | Move from producing every line manually to specifying, reviewing, integrating and operating reliable systems. |
| **Web & App Developer** | Front-end, full-stack, freelance, agency, no-code and low-code application builders. | Compete on product understanding, accessibility, integration, performance, security and complete delivery—not boilerplate alone. |
| **Mobile Developer** | Native iOS/Android and cross-platform Flutter or React Native developers. | Build expertise in device behavior, app-store quality, privacy, observability and polished end-to-end experiences. |
| **QA & Test Engineer** | Manual testers, automation engineers, quality analysts and software-development engineers in test. | Become the professional who designs risk-based quality strategy, verifies AI output and builds dependable automated evidence. |
| **IT Support & Operations** | Help-desk, desktop support, systems operations and junior cloud professionals. | Use AI to resolve routine requests faster while specializing in diagnosis, automation, security and difficult escalations. |
| **Data Analyst & BI Professional** | Analysts who clean data, build reports, create dashboards and explain business performance. | Compete on data quality, metric design, causal caution, business interpretation and decision-ready communication. |
| **Cybersecurity Professional** | Security analysts, governance specialists, SOC staff, application-security professionals and incident responders. | Become stronger at threat modeling, evidence validation, response judgment, governance and secure automation. |
| **Product Manager** | Product managers, product owners and business analysts connecting customer needs to delivery teams. | Compete on choosing the right problem, synthesizing conflicting evidence, prioritizing trade-offs and aligning people around outcomes. |
| **Engineering Lead or Manager** | Technical leads, engineering managers, architects and technology founders. | Create safe AI development standards, redesign workflows, measure outcomes and protect quality as generation volume increases. |
| **CS Student or New Graduate** | Students, bootcamp graduates and people entering software or IT careers. | Use AI as a tutor and accelerator while proving that you can explain, test, debug and deploy what you build. |

## Business & Operations

| Pathway | Intended audience | Human advantage shift |
|---|---|---|
| **Administrative & Office Professional** | Administrative assistants, executive assistants, coordinators, data-entry staff and office professionals. | Move from processing information manually to coordinating people, exceptions, priorities and trusted workflows. |
| **Project & Program Manager** | Project coordinators, project managers, program managers and PMO professionals. | Compete on dependency judgment, negotiation, escalation, decision quality and keeping people aligned under uncertainty. |
| **Operations & Logistics Professional** | Operations coordinators, logistics planners, procurement staff and process-improvement professionals. | Compete on exception management, supplier relationships, process design, safety and accountable operational decisions. |
| **Accountant & Bookkeeper** | Bookkeepers, accounting technicians, accountants and finance-operations staff. | Compete on controls, exception investigation, compliance, interpretation and trusted advice—not manual transaction entry alone. |
| **Financial Analyst** | FP&A, investment support, commercial finance and reporting professionals. | Compete on assumptions, scenario design, data integrity, decision framing and accountable financial interpretation. |
| **Customer Support & Contact Centre** | Customer-service representatives, contact-centre agents, support specialists and support team leads. | Compete on empathy, difficult-case judgment, escalation, retention and improving the knowledge system behind support. |
| **Sales & Business Development** | Sales representatives, account executives, business-development staff and revenue leaders. | Compete on trust, discovery, negotiation, commercial judgment and creating differentiated customer value. |
| **HR & Recruiting Professional** | Recruiters, HR coordinators, talent partners and people-operations professionals. | Compete on fair judgment, human relationships, organizational context, sensitive-case handling and responsible workforce design. |

## Creative & Communication

| Pathway | Intended audience | Human advantage shift |
|---|---|---|
| **Marketing & Content Professional** | Digital marketers, content strategists, social-media professionals and campaign managers. | Compete on audience insight, positioning, brand distinctiveness, experimentation and editorial judgment. |
| **Graphic & UI Designer** | Graphic designers, UI designers, brand designers and digital creative professionals. | Compete on concept quality, design systems, accessibility, taste, user understanding and consistent execution. |
| **Writer, Editor & Communications Professional** | Writers, editors, corporate communicators, technical writers and publishing professionals. | Compete on reporting, voice, structure, fact-checking, editorial judgment and accountable communication. |
| **Media & Video Producer** | Video editors, producers, podcasters, presentation creators and digital media professionals. | Compete on story, directing, rights, authenticity, production judgment and audience experience. |

## Education & Knowledge Work

| Pathway | Intended audience | Human advantage shift |
|---|---|---|
| **Teacher, Tutor & Trainer** | School teachers, tutors, instructors, corporate trainers and learning designers. | Compete on motivation, diagnosis, safeguarding, curriculum judgment, human relationships and designing deep learning experiences. |
| **Researcher & Academic** | Academic researchers, laboratory staff, research assistants, policy researchers and postgraduate students. | Compete on question quality, methods, evidence, reproducibility, disciplinary judgment and research integrity. |

## Regulated & Professional Services

| Pathway | Intended audience | Human advantage shift |
|---|---|---|
| **Legal Assistant & Paralegal** | Legal assistants, paralegals, law clerks and legal-operations staff working under applicable professional rules. | Compete on source verification, procedure, client context, confidentiality and professional accountability. |
| **Healthcare Administration** | Clinic administrators, medical-office staff, health-information staff and non-clinical healthcare operations professionals. | Compete on privacy, patient experience, regulatory procedure, exception handling and safe coordination across care teams. |

## Independent Work & Small Business

| Pathway | Intended audience | Human advantage shift |
|---|---|---|
| **Small-Business Owner** | Owners and operators of small service, retail, local and online businesses. | Use AI to remove administrative drag while protecting customer trust, quality, cash control and the distinct value of the business. |
| **Freelancer & Consultant** | Independent professionals selling expertise, project delivery or creative services. | Compete on diagnosis, specialized judgment, trust, integration and packaged outcomes rather than unstructured hours. |

## How the taxonomy is used

Each pathway contains:

- An exposure baseline used only as a coaching input—not a probability of job loss.
- Common tasks and four profession-specific examples: automate, accelerate, human-led and develop.
- Task keywords that help the deterministic engine classify the user’s own work.
- Human-value strengths, starter productivity experiments and an evidence-producing portfolio project.
- Scoped tool and public learning-resource IDs.
- Adjacent pathways that retain useful domain experience rather than recommending an unnecessary career reset.

The catalogs are stored in `app/data/tracks.json`, `app/data/tools.json` and `app/data/resources.json`. Run `python scripts/validate_catalog.py` after any catalog change.
