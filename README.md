# Qy2kClock

[![Qy2kClock dashboard showing the RSA-2048 countdown, the P-256 selector, and the probability chart](docs/dashboard.png)](https://hirandas2610.github.io/qy2kclock/)

**How much time might we have before a quantum computer can break widely used cryptography?**

I built [Qy2kClock](https://hirandas2610.github.io/qy2kclock/) to give people a clearer view of what is happening in quantum computing, what the evidence tells us, and when a practical break might become possible. It is a static dashboard with a countdown, a probability chart, and source links that explain what moved the clock. Switch between forecast targets to see their own charts, evidence reviews, and history.

**Q-Day** is when a quantum computer could break widely used public-key cryptography in a practical amount of time. Each clock models a specific 24-hour benchmark.

- **RSA-2048** is the default clock. Its benchmark is breaking an RSA-2048 key within 24 hours.
- **ECC · NIST P-256** is an exploratory clock. Its benchmark is recovering a NIST P-256 private key from its public key within 24 hours.
- **Planned:** More algorithms with separate forecasts.

### Why RSA-2048 and P-256?

- **RSA-2048** is widely used for digital signatures, including in website certificates. It is the default clock because the expert survey behind the forecast asks when a quantum computer might break an RSA-2048 key within 24 hours. [TLS guidance](https://www.rfc-editor.org/rfc/rfc9325.html#section-4.4) · [2025 survey](https://globalriskinstitute.org/publication/quantum-threat-timeline-report-2025b/)
- **NIST P-256** is a widely deployed elliptic curve used for digital signatures and key agreement. It gets its own clock because breaking it requires different quantum resources. Its exploratory forecast uses a study that estimated both benchmarks under the same hardware assumptions and 24-hour limit. [TLS guidance](https://www.rfc-editor.org/rfc/rfc9325.html#section-4.2) · [Paired resource estimates](https://globalriskinstitute.org/publication/gri-quantum-risk-assessment-report-part-5-a-resource-estimation-framework-for-quantum-attacks-against-cryptographic-functions-recent-developments/)

## How the clock works

Think of each clock as a weather forecast for its target. **P50** is the date by which the model gives that target a 50% chance of being reached. **P10** and **P90** show the dates for a 10% and 90% chance. The countdown ticks every second toward whichever date you select. The chart shows the estimated chance by January 1 of each year.

### How the probabilities are calculated

1. **Log-logistic curve.** Fit a smooth probability curve through the midpoints of the expert survey’s ranges, 38.5% at 10 years and 60.5% at 15 years. [GRI and evolutionQ survey](https://globalriskinstitute.org/publication/quantum-threat-timeline-report-2025b/)
2. **Scenario averaging.** Convert each approved qubit estimate revision into doublings with `log₂(new ÷ previous)`. A halving counts as one doubling in the opposite direction. Add the revisions and limit their total to four doublings in either direction. Shift the curve using three equally weighted assumptions of 1, 2, or 4 years per doubling, then average the curves. The model assumes the benchmark had yet to be reached on the survey date.
3. **Binary search.** Find the first UTC date where the curve reaches each probability threshold. The dashboard shows P10, P50, and P90. If the approved inputs stay the same, these dates stay fixed.

The P-256 clock starts from the same survey curve and adjusts it using a 2020 study that estimated both tasks on the same hardware model. The P-256 dates are exploratory and depend on the assumed hardware. A newer modeling preprint shows that different assumptions can change which task becomes practical first. [Paired resource estimates](https://globalriskinstitute.org/publication/gri-quantum-risk-assessment-report-part-5-a-resource-estimation-framework-for-quantum-attacks-against-cryptographic-functions-recent-developments/) · [Neutral-atom preprint](https://arxiv.org/abs/2603.28627)

Discovery feeds are shared across both clocks. The updater collects research, announcements, and public posts through the last complete UTC day. A discovery can affect a forecast once its evidence has been reviewed and accepted for that target.

~~~mermaid
flowchart TD
  A["Daily discovery from research, announcements, and public posts"] --> B["Filter and remove duplicates"]
  B --> C["Show the shared Discovery feeds"]
  B --> D["Review the original study and compare its measurements"]
  D --> E{"Did approved inputs change for this target?"}
  E -- Yes --> F["Apply three hardware growth scenarios to the survey curve"]
  E -- No --> G["Keep the forecast dates"]
  F --> H["Save the target’s P10, P50, P90 and explain any change"]
  G --> H
  H --> I["Browser reads forecast.json and ticks every second"]
~~~

## How project readiness works

Each card follows a **named project** in technology, banking and finance, telecom, or crypto. A project can be in **Planning**, **Testing**, or **In Production**. Each stage has four checks. If the evidence documents three of the four, the bar shows **75% of that stage’s checks**. The project card separately reports any measured deployment or test results, and lists the cryptography used, tested, or proposed. Expand **Evidence** to see the checks and sources.

**Authority migration targets vs. Q-Day** shows when a standards body, regulator, or protocol authority says a migration is due. The timeline compares each sector’s earliest verified deadline from monitored sources with the selected forecast. If only a standards milestone is available, the timeline labels it separately. If there is neither, it shows **No verified deadline yet**. Expand **View evidence** for the issuer, scope, and source. The technology card tracks Cloudflare’s visitor-to-edge TLS. The timeline separately shows NIST’s general phaseout after 2035, with earlier dates and exceptions for some uses. [NIST IR 8547](https://csrc.nist.gov/pubs/ir/8547/final)

## Run locally or extend

Use Python 3.10 or later. The static site needs no database, API keys, or package installation.

~~~sh
python -m http.server 8765 --bind 127.0.0.1 --directory site
~~~

Open [localhost:8765](http://127.0.0.1:8765/). The bundled data works offline. Refresh the snapshot and run the tests with:

~~~sh
python scripts/update.py
python -m unittest discover -s tests -t .
~~~

- **Dashboard:** HTML, CSS, JavaScript, and the JSON snapshots live in [site/](site/).
- **Sources and model:** Source collection starts in [scripts/update.py](scripts/update.py). Approved clock evidence lives in [evidence/registry.json](evidence/registry.json), and the probability model lives in [scripts/model.py](scripts/model.py).
- **Tests:** [tests/](tests/) covers forecasting, announcement parsing, and authority deadline collection. The tests use sample data and run without network access.
- **Readiness:** Update reviewed project checks and standards milestones in [site/data/readiness.json](site/data/readiness.json). The daily deadline collector is in [scripts/readiness_targets.py](scripts/readiness_targets.py).

For free hosting, publish the static site through GitHub Pages after testing. Set **Pages → Build and deployment** to **GitHub Actions**, then run **Update and publish qy2kclock**. The supplied workflow refreshes and publishes the snapshot daily at 08:37 UTC. [GitHub Pages setup](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

## Author

Created by **Hiran Das**.

## License

The Qy2kClock source code is available under the [MIT License](LICENSE).
