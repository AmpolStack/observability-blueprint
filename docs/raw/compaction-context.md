Objective
- Design a medium-quality, fully open-source/free observability scheme for distributed microservices (NestJS, Next.js, ASP.NET/C#, Python) running on AWS VMs (production) and Docker on an on-premise server, covering logs, telemetry, metrics, traces, performance, app health, plus AWS service state and cost.
- Produce comparison documentation with diagrams, and evaluate which of two candidate stacks to adopt by testing locally.
Requirements
- Open source and free (no licenses).
- Mandatory multi-language support: NestJS, Next.js, ASP.NET, C#, Python.
- Coverage requested: 1) app logs, 2) telemetry, 3) metrics, 4) traces, 5) performance, 6) app state via healthchecks or better.
- Optional/extended: AWS service state, service consumption, compute spend, usage peaks, root causes of outages.
- Comparison must cover: performance, ease of configuration, operational weight, needs coverage, tool access, computational needs, VM needs, resource consumption, configuration simplicity, framework/language support, and usage-flow comparison.
- Deliverables must be one or several documents, all with diagrams, "the more pertinent diagrams the better".
- Reply language: Spanish (neutral, professional). Code/identifiers in English.
- At most one question at a time; short answers by default.
Decisions
- OpenTelemetry is the mandatory instrumentation standard (solves the multi-language requirement); OTLP (4317 gRPC / 4318 HTTP) is the only protocol.
- Collector in two layers: agent per host + gateway central; push model from origin to gateway so on-prem needs no inbound exposure.
- Two backend profiles compared: A = LGTM modular (Grafana + Prometheus/VictoriaMetrics + Loki + Tempo), B = SigNoz (ClickHouse-based all-in-one), C = ELK/OpenSearch + Jaeger (rejected for this scale).
- Canonical decisions D1–D13 recorded in README.md (incl. mandatory trace_id in JSON logs, forbidden high-cardinality metric labels, tail sampling 100% errors / >p95 and 10–20% rest, alerts in Git, YACE for CloudWatch, CUR→Athena for cost, three-layer health).
- Weighted comparison score: A = 3.75, B = 4.35, C = 2.45 → B recommended if ≥4 vCPU / 8–16 GB available; A if hardware is tight or profiling/UI-split is needed.
- Corrected SigNoz figures: Docker standalone minimum 4 GB RAM; Kubernetes minimum 4 vCPU / 8 GB; HA reference ≈56 vCPU / ≈152 GiB (10 pods). Earlier "8 GB minimum" claim was an overstatement, acknowledged.
- Egress economics: on-prem→AWS ingress is free; AWS→internet costs ≈0.09 USD/GB, so backend in AWS is the correct placement for this case.
- Docs placed in a new standalone folder (not a git repo), not inside existing projects.
Work State
Completed
- README.md (71 lines): canonical decisions D1–D13, glossary, diagram conventions, honesty rule for numbers.
- 01-comparativa-plataformas.md (347 lines, 9 diagrams): 11-dimension matrix, need-coverage matrix, VM specs per profile, weighted scoring, decision tree, flow comparison.
- 02-arquitectura-topologia.md (610 lines, 13 diagrams).
- 03-flujos-de-uso.md (745 lines, 11 diagrams).
- 04-integracion-lenguajes.md (1,019 lines, 10 diagrams).
- 05-dimensionamiento-y-operacion.md (486 lines, 9 diagrams).
- 06-roadmap-y-riesgos.md (615 lines, 9 diagrams): 6 phases, 7 ADRs, risks, anti-patterns, production checklist.
- Structural lint passed: 61 mermaid blocks, all closed, no forbidden dialects, "Qué muestra/Qué implica" pairs complete, SigNoz/egress figures consistent across docs.
- Fixed a missing "Qué implica" after the sequenceDiagram at 01-comparativa-plataformas.md §10.2.
- Read the on-prem specs from temp.md and diagnosed capacity: over quota for both stacks.
Active
- Comparing the two stacks on the user's local laptop before deciding; discussion of whether the UI must live in Docker.
Blocked
- Cannot run or validate any compose stack: Docker Desktop is not running on the Windows host (failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine).
- On-prem capacity is insufficient: 2.8 GiB RAM available, 2.2 GB free on a 96%-full ubuntu-vg/ubuntu-lv, 0 B swap, CPU count unreported.
- Docker docker ps/nproc of the Ubuntu VM not yet provided by the user.
Next Move
1. Await the user's answer to the pending question: whether to build the lab (two docker-compose files, one per profile, plus a shared load generator and 07-laboratorio-comparativo.md).
2. If approved, write both compose stacks and the lab protocol; start Docker Desktop first to validate.
3. Obtain nproc, lscpu, and docker ps output from the on-premise Ubuntu VM to confirm whether the collector alone fits.
Relevant Files
- C:\Users\hsperez\observability-blueprint\README.md: canonical decisions D1–D13 all docs depend on.
- C:\Users\hsperez\observability-blueprint\01-comparativa-plataformas.md: the core comparison; profile A/B recommendation and weights.
- C:\Users\hsperez\observability-blueprint\02-arquitectura-topologia.md: network topology, agent/gateway layers, backend placement and egress arithmetic.
- C:\Users\hsperez\observability-blueprint\03-flujos-de-uso.md: 11 operational flows with queries.
- C:\Users\hsperez\observability-blueprint\04-integracion-lenguajes.md: per-language instrumentation, package names flagged "verify at install".
- C:\Users\hsperez\observability-blueprint\05-dimensionamiento-y-operacion.md: volume formulas, scenarios, retention, runbooks.
- C:\Users\hsperez\observability-blueprint\06-roadmap-y-riesgos.md: phases, ADRs, risks, production checklist.
- C:\Users\hsperez\observability-blueprint\temp.md: on-prem free -h, lspci, lsblk, df -h output.
Important Context
- No git repository exists at C:\Users\hsperez; nothing is committed or under review.
- The on-prem box is an Ubuntu 24 VMware VM: 7.8Gi RAM (5.0 used, 2.8 available), 50G disk with LVM (/dev/mapper/ubuntu--vg-ubuntu--lv 47G, 42G used, 2.2G free, 96%), no swap, VMware SVGA (128M vRAM, irrelevant), SMB mounts from //192.168.100.209 with 859G free.
- Expansion path given: vSphere disk 50→200 GB + RAM 8→16 GB, then growpart /dev/sda 3 → pvresize → lvextend -l +100%FREE → resize2fs.
- User laptop: Intel Core 7 240H (10 cores / 16 threads), 31.6 GB RAM (16.6 free), 954 GB NVMe (804 GB free on C:).
- Docker Desktop WSL2 defaults to 50% RAM (≈15.8 GB), adjustable in C:\Users\hsperez\.wslconfig.
- Key correction delivered: the OTel Collector stores nothing and has no query API, so "a local container reading the on-prem collector" is impossible. The UI is a browser tab, not a container; what can be split is collection vs. storage+UI.
- Splitting difference: Grafana is stateless and can point datasources at remote Prometheus/Loki/Tempo (valid topology); SigNoz UI + query-service + ClickHouse are one block with no supported remote-UI mode.
- Valid topologies: on-prem collector → AWS backend (production); on-prem collector → laptop backend (lab, LAN 192.168.100.x, ports 4317/4318 opened in Windows firewall); AWS storage + local Grafana (profile A only).
- All diagram/inventory numbers in the docs are orders of magnitude marked ≈; nothing was rendered as Mermaid, only syntax-inspected.