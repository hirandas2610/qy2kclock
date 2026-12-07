const dateFormat = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeZone: "UTC" });
const dayMs = 86400000;
const byId = (id) => document.getElementById(id);
const utc = (day) => Date.parse(day + "T00:00:00Z");
const formatDay = (day) => dateFormat.format(utc(day));
const percent = (value) => Math.round(value * 100) + "%";
const sourceLinks = {
  arXiv: "https://arxiv.org/list/quant-ph/recent",
  "Phys.org": "https://phys.org/physics-news/quantum-physics/",
  Bluesky: "https://bsky.app/profile/quantph-bot.bsky.social",
};

function addLink(parent, text, href) {
  const link = document.createElement("a");
  link.textContent = text;
  link.href = href;
  parent.append(link);
}

function setupClock(snapshot) {
  const choices = document.querySelectorAll("button[data-p]");
  const headings = { 10: "Earlier countdown", 50: "Median countdown", 90: "Later countdown" };
  let target;
  const motion = matchMedia("(prefers-reduced-motion: no-preference)");
  function setDigit(id, value, width) {
    const digit = byId(id);
    const text = String(value).padStart(width, "0");
    if (digit.textContent === text) return;
    digit.textContent = text;
    if (motion.matches) {
      const frames = id === "seconds"
        ? [{ opacity: 0.62, transform: "translateY(4px)" }, { opacity: 1, transform: "translateY(0)" }]
        : [{ opacity: 0.43, transform: "translateY(10px)" }, { opacity: 1, transform: "translateY(0)" }];
      digit.animate(frames, { duration: id === "seconds" ? 250 : 380, easing: "cubic-bezier(.2,.75,.25,1)" });
    }
  }
  const tick = () => {
    const now = new Date();
    const anniversary = new Date(now);
    const targetYear = new Date(target).getUTCFullYear();
    let years = Math.max(0, targetYear - now.getUTCFullYear());
    anniversary.setUTCFullYear(now.getUTCFullYear() + years);
    if (years && anniversary.getTime() > target) {
      years -= 1;
      anniversary.setTime(now.getTime());
      anniversary.setUTCFullYear(now.getUTCFullYear() + years);
    }
    const seconds = Math.max(0, Math.floor((target - anniversary.getTime()) / 1000));
    const minutes = Math.floor(seconds / 60);
    setDigit("years", years, 2);
    setDigit("days", Math.floor(minutes / 1440), 3);
    setDigit("hours", Math.floor(minutes / 60) % 24, 2);
    setDigit("minutes", minutes % 60, 2);
    setDigit("seconds", seconds % 60, 2);
  };
  const select = (p) => {
    target = utc(snapshot.quantiles[p]);
    byId("clock-title").textContent = headings[p];
    byId("target").textContent = p + "% probability by " + formatDay(snapshot.quantiles[p]) + " UTC";
    choices.forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.p === p)));
    tick();
  };
  choices.forEach((button) => button.addEventListener("click", () => select(button.dataset.p)));
  select("50");
  setInterval(tick, 1000);
  return (next) => { snapshot = next; select("50"); };
}

function setupChart(snapshot) {
  const canvas = byId("curve");
  const slider = byId("year");
  const theme = getComputedStyle(canvas);
  const color = (name) => theme.getPropertyValue(name).trim();
  let points, start, end;
  function setSnapshot(next) {
    points = next.curve;
    start = utc(points[0].day);
    end = utc(points.at(-1).day);
    slider.min = 1;
    slider.max = points.length - 1;
    slider.value = points.findIndex((point) => point.p >= 0.5);
    const checks = [10, 50, 90].map((p) => {
      const label = document.createElement("span");
      label.textContent = "P" + p + " · " + formatDay(next.quantiles[p]);
      return label;
    });
    byId("checks").replaceChildren(...checks);
    draw();
  }

  function draw() {
    const point = points[Number(slider.value)];
    const year = point.day.slice(0, 4);
    const label = year + " · " + percent(point.p);
    byId("year-value").textContent = label;
    slider.setAttribute("aria-valuetext", "January " + year + ", " + percent(point.p) + " probability");

    const { width, height } = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.scale(ratio, ratio);
    const left = 49, right = width - 16, top = 13, bottom = height - 27;
    const x = (day) => left + (utc(day) - start) / (end - start) * (right - left);
    const y = (p) => bottom - p * (bottom - top);
    ctx.font = "13px " + color("--font-clock");
    ctx.fillStyle = color("--text-secondary");
    ctx.strokeStyle = color("--border");
    for (const p of [0, 0.25, 0.5, 0.75, 1]) {
      ctx.textAlign = "right";
      ctx.fillText(percent(p), left - 8, y(p) + 4);
      ctx.beginPath();
      ctx.moveTo(left, y(p));
      ctx.lineTo(right, y(p));
      ctx.stroke();
    }
    const stride = width < 550 ? 10 : 5;
    for (const entry of points.slice(1)) {
      const tickYear = Number(entry.day.slice(0, 4));
      if (tickYear % stride || x(entry.day) > right - 10) continue;
      ctx.textAlign = "center";
      ctx.fillText(tickYear, x(entry.day), height - 5);
    }
    const trace = () => {
      points.forEach((entry, i) => {
        if (i === 0) ctx.moveTo(x(entry.day), y(entry.p));
        else ctx.lineTo(x(entry.day), y(entry.p));
      });
    };
    const shade = ctx.createLinearGradient(0, top, 0, bottom);
    shade.addColorStop(0, color("--chart-fill-start"));
    shade.addColorStop(1, color("--chart-fill-end"));
    ctx.beginPath();
    trace();
    ctx.lineTo(right, bottom);
    ctx.lineTo(left, bottom);
    ctx.closePath();
    ctx.fillStyle = shade;
    ctx.fill();
    ctx.beginPath();
    trace();
    ctx.strokeStyle = color("--chart-line");
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(x(point.day), bottom);
    ctx.lineTo(x(point.day), y(point.p));
    ctx.strokeStyle = color("--chart-guide");
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(x(point.day), y(point.p), 5, 0, 2 * Math.PI);
    ctx.fillStyle = color("--chart-line");
    ctx.fill();
  }

  slider.addEventListener("input", draw);
  document.fonts?.ready.then(draw);
  new ResizeObserver(draw).observe(canvas);
  setSnapshot(snapshot);
  return setSnapshot;
}

function showEvidence(snapshot) {
  const statuses = Object.values(snapshot.sources);
  const summary = snapshot.trackingSince
    ? "Discovery window through " + formatDay(snapshot.evidenceDay) + " UTC" +
      (statuses.some((status) => status === "unavailable" || status === "partial") ? " · Incomplete feed coverage" : "")
    : "Automated feed collection has yet to run.";
  byId("evidence-summary").textContent = summary;
  for (const [source, status] of Object.entries(snapshot.sources)) {
    const item = document.createElement("li");
    addLink(item, source, sourceLinks[source] || snapshot.researchWatchlist[source]);
    item.append(" · " + status);
    byId("sources").append(item);
  }
  const announcements = snapshot.evidence;
  const posts = announcements.flatMap((entry) => (entry.xPosts || []).map((url) => ({
    ...entry,
    id: "x:" + url.split("/").at(-1),
    source: "X",
    publisher: entry.source,
    primaryUrl: entry.url,
    url,
  })));
  const entries = [...announcements, ...posts].sort((a, b) => b.day.localeCompare(a.day));
  const filters = byId("feed-filters");
  const results = byId("signals");
  const search = byId("feed-search");
  const date = byId("feed-date");
  const previous = byId("feed-previous");
  const next = byId("feed-next");
  const pageSize = 12;
  const buttons = new Map();
  let selectedSource = "All";
  let page = 0;

  for (const day of new Set(entries.map((entry) => entry.day))) {
    const option = document.createElement("option");
    option.value = day;
    option.textContent = formatDay(day);
    date.append(option);
  }

  function forSource(source, candidates, primaryPapers) {
    const seen = new Set();
    return candidates.filter((entry) => {
      if (source === "All" ? entry.source === "X" : entry.source !== source) return false;
      if (source === "All" && entry.source === "Bluesky" && entry.paper && primaryPapers.has(entry.paper)) return false;
      const key = entry.paper || entry.id;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }

  function render() {
    const query = search.value.trim().toLowerCase();
    const candidates = entries.filter((entry) =>
      (!date.value || entry.day === date.value) && discoveryTitle(entry).toLowerCase().includes(query));
    const primaryPapers = new Set(candidates.filter((entry) => entry.source === "arXiv").map((entry) => entry.paper));
    const items = forSource(selectedSource, candidates, primaryPapers);
    for (const [source, button] of buttons) {
      button.textContent = source + " · " + forSource(source, candidates, primaryPapers).length;
    }

    const offset = page * pageSize;
    const end = Math.min(offset + pageSize, items.length);
    results.replaceChildren();
    let list;
    let lastDay;
    for (const entry of items.slice(offset, end)) {
      if (entry.day !== lastDay) {
        const heading = document.createElement("h3");
        heading.className = "feed-date-heading";
        const time = document.createElement("time");
        time.dateTime = entry.day;
        time.textContent = formatDay(entry.day) + " UTC";
        heading.append(time);
        list = document.createElement("ul");
        list.className = "feed-list";
        results.append(heading, list);
        lastDay = entry.day;
      }
      const item = document.createElement("li");
      const meta = document.createElement("p");
      meta.className = "feed-meta";
      const badge = document.createElement("span");
      badge.className = "feed-badge";
      badge.textContent = entry.source === "X" ? "X · " + entry.publisher : entry.source;
      meta.append(badge);

      const heading = document.createElement("h4");
      const title = discoveryTitle(entry);
      const paper = /^\d{4}\.\d{4,5}$/.test(entry.paper) ? "https://arxiv.org/abs/" + entry.paper : null;
      const primary = entry.primaryUrl || paper;
      addLink(heading, title || "View discovery", primary || entry.url);
      item.append(meta, heading);
      const decision = snapshot.evidenceDecisions?.[entry.paper || entry.id];
      if (decision) {
        const detail = document.createElement("p");
        detail.className = "feed-decision";
        if (decision.status === "approved") {
          const impacts = decision.targets.map((target) => {
            const forecast = target === "P-256" ? snapshot.p256 : snapshot;
            return target + " · " + movementText(forecast?.movement.items.find((change) =>
              change.automatic && change.url === forecast.modelInputs["auto:" + target]?.url)?.days);
          });
          detail.textContent = "Approved evidence · " + impacts.join(" / ");
        } else {
          detail.textContent = "Discovery only · " + decision.reason;
        }
        item.append(detail);
      }
      if (entry.xPosts?.length || (primary && primary !== entry.url && entry.source === "Bluesky")) {
        const links = document.createElement("div");
        links.className = "feed-links";
        if (entry.source === "X" || entry.source === "Bluesky") {
          addLink(links, "View " + entry.source + " post", entry.url);
        } else {
          (entry.xPosts || []).forEach((url, index) => {
            addLink(links, "View X post" + (index ? " " + (index + 1) : ""), url);
          });
        }
        item.append(links);
      }
      list.append(item);
    }

    const count = byId("feed-count");
    count.textContent = items.length
      ? "Showing " + (offset + 1) + "–" + end + " of " + items.length + (items.length === 1 ? " discovery" : " discoveries")
      : query || date.value ? "No discoveries match these filters."
      : selectedSource === "X" ? "No public X posts were linked from the collected announcements."
      : selectedSource === "All" ? "No discoveries in this snapshot." : "No discoveries from " + selectedSource + " in this snapshot.";
    byId("feed-pagination").hidden = items.length <= pageSize;
    previous.disabled = page === 0;
    next.disabled = end >= items.length;
  }

  function resetPage() {
    page = 0;
    render();
  }

  for (const source of ["All", ...Object.keys(snapshot.sources), "X"]) {
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-pressed", String(source === "All"));
    button.addEventListener("click", () => {
      selectedSource = source;
      for (const filter of buttons.values()) filter.setAttribute("aria-pressed", String(filter === button));
      resetPage();
    });
    buttons.set(source, button);
    filters.append(button);
  }

  search.addEventListener("input", resetPage);
  date.addEventListener("change", resetPage);
  previous.addEventListener("click", () => { page -= 1; render(); });
  next.addEventListener("click", () => { page += 1; render(); });
  render();
}

function discoveryTitle(entry) {
  const title = entry.title.replace(/https?:\/\/\S.*$/u, "").trim();
  return entry.source === "Bluesky" && entry.paper && title.includes(": ")
    ? title.slice(title.indexOf(": ") + 2) : title;
}

function movementText(days) {
  if (!days) return "Median unchanged";
  return Math.abs(days) + (Math.abs(days) === 1 ? " day " : " days ") + (days < 0 ? "closer" : "later");
}

function showHistory(history) {
  const changes = byId("history-changes");
  const note = byId("history-note");
  const panel = byId("history-panel");
  const daily = byId("history");
  const count = byId("history-count");
  const more = byId("history-more");
  changes.replaceChildren();
  daily.replaceChildren();
  panel.hidden = history.length === 0;

  const movements = history.filter((entry) => entry.days !== 0).slice(0, 5);
  changes.hidden = movements.length === 0;
  const latestMovement = history.findIndex((entry) => entry.days !== 0);
  note.hidden = latestMovement === 0;
  note.textContent = latestMovement < 0 ? "No median changes recorded yet."
    : latestMovement === 1 ? "No median change in the latest daily check."
    : "No median change in the last " + latestMovement + " daily checks.";

  for (const entry of movements) {
    const item = document.createElement("li");
    const previousMedian = dateFormat.format(utc(entry.median) - entry.days * dayMs);
    const dates = document.createElement("small");
    dates.textContent = previousMedian + " → " + formatDay(entry.median) + " · median";
    item.append(formatDay(entry.day) + " · " + movementText(entry.days), dates);
    changes.append(item);
  }

  let shown = 0;
  function showBatch() {
    for (const entry of history.slice(shown, shown + 14)) {
      const item = document.createElement("li");
      item.textContent = formatDay(entry.day) + " · " + formatDay(entry.median) + " median · " + movementText(entry.days);
      daily.append(item);
      shown += 1;
    }
    count.textContent = "Showing " + shown + " of " + history.length + (history.length === 1 ? " check" : " checks");
    more.hidden = shown >= history.length;
  }
  more.onclick = showBatch;
  showBatch();
}

function showMovement(snapshot) {
  for (const id of ["changes", "reviews"]) byId(id).replaceChildren();
  const reviewCount = snapshot.reviews.length;
  byId("review-panel").hidden = reviewCount === 0;
  byId("review-summary").textContent = "Reviewed developments (" + reviewCount + ")";
  for (const id of ["clock-movement", "movement-result"]) delete byId(id).dataset.direction;
  const { movement } = snapshot;
  if (movement.days < 0) {
    byId("clock-movement").dataset.direction = "closer";
    byId("movement-result").dataset.direction = "closer";
  }
  byId("clock-movement").textContent = movementText(movement.days);
  byId("movement-result").textContent = movementText(movement.days);
  byId("comparison").textContent = movement.items.length
    ? formatDay(movement.previousMedian) + " → " + formatDay(snapshot.quantiles[50]) + " · median"
    : "No change to the approved model inputs for " + snapshot.label + " in this update.";
  for (const entry of movement.items) {
    const item = document.createElement("li");
    const impact = document.createElement("strong");
    impact.textContent = entry.change + " · " + movementText(entry.days);
    item.append(impact, " · ");
    addLink(item, entry.title, entry.url);
    const detail = document.createElement("small");
    const comparison = entry.comparison;
    detail.textContent = comparison.previousQubits.toLocaleString() + " → " +
      comparison.updatedQubits.toLocaleString() + " physical qubits · " + comparison.matchedConditions;
    item.append(detail);
    addLink(item, "Previous estimate", comparison.previousUrl);
    byId("changes").append(item);
  }
  for (const entry of snapshot.reviews) {
    const card = document.createElement("article");
    card.className = "review";
    const meta = document.createElement("small");
    meta.textContent = entry.typeLabel + " · " + formatDay(entry.day);
    const title = document.createElement("h4");
    title.textContent = entry.title;
    const measurement = document.createElement("p");
    measurement.textContent = entry.measurement;
    const reason = document.createElement("p");
    const label = document.createElement("strong");
    label.className = "impact";
    label.textContent = entry.url === snapshot.bridge?.url ? "Scenario anchor. " :
      entry.automatic ? "Automatically approved. " :
      "doublings" in entry ? "Used in forecast. " : "No timer impact. ";
    reason.append(label, entry.reason);
    card.append(meta, title, measurement, reason);
    if (entry.automatic) {
      const details = document.createElement("p");
      details.textContent = entry.comparison.matchedConditions;
      card.append(details);
      addLink(card, "Baseline estimate", entry.comparison.previousUrl);
      if (entry.supersedesUrl !== entry.comparison.previousUrl) {
        addLink(card, "Superseded estimate", entry.supersedesUrl);
      }
    }
    addLink(card, entry.source, entry.url);
    byId("reviews").append(card);
  }
  showHistory(snapshot.history);
}

function showReadinessTimeline(domains, authorityTargets, snapshot) {
  if (!snapshot) return;
  const p10 = utc(snapshot.quantiles[10]);
  const p50 = utc(snapshot.quantiles[50]);
  const p90 = utc(snapshot.quantiles[90]);
  const published = Object.values(snapshot.readinessTargets?.targets || {});
  const targets = domains.map((domain) => {
    const deadlines = published
      .filter((entry) => entry.domain === domain.name && Number.isFinite(utc(entry.date)))
      .sort((a, b) => a.date.localeCompare(b.date) || a.label.localeCompare(b.label));
    const milestone = authorityTargets[domain.name];
    const confirmed = deadlines.length > 0;
    const evidence = confirmed ? deadlines : Number.isFinite(utc(milestone?.date)) ? [milestone] : [];
    const date = evidence.length ? utc(evidence[0].date) : null;
    return { domain, evidence, confirmed, date };
  });
  const start = Math.min(utc(snapshot.asOf), p10, ...targets.map(({ date }) => date ?? p10));
  const end = Math.max(start + dayMs, p90, ...targets.map((entry) => entry.date ?? start));
  const position = (date) => Math.max(0, Math.min(100, 100 * (date - start) / (end - start)));
  const rows = byId("readiness-timeline-rows");
  rows.replaceChildren();

  for (const { domain, evidence, confirmed, date } of targets) {
    const row = document.createElement("div");
    row.className = "readiness-timeline-row";
    const name = document.createElement("strong");
    name.textContent = domain.name;
    const track = document.createElement("div");
    track.className = "readiness-track";
    track.dataset.target = date === null ? "unknown" : confirmed ? "published" : "suggested";
    track.setAttribute("aria-hidden", "true");
    track.style.setProperty("--p10", position(p10) + "%");
    track.style.setProperty("--p90", position(p90) + "%");
    track.style.setProperty("--p50", position(p50) + "%");
    const detail = document.createElement("p");
    if (date === null) {
      detail.textContent = "No verified deadline yet.";
    } else {
      track.style.setProperty("--target", position(date) + "%");
      const gap = (p50 - date) / dayMs;
      const distance = Math.abs(gap);
      const interval = distance >= 365
        ? new Intl.NumberFormat("en", {maximumFractionDigits: 1}).format(distance / 365.2425) + " years"
        : distance + (distance === 1 ? " day" : " days");
      const lead = evidence[0];
      const label = confirmed ? "Earliest tracked deadline" : "Standards milestone";
      const deadline = lead.deadlineLabel && lead.deadlineLabel !== lead.date
        ? lead.deadlineLabel : dateFormat.format(date);
      detail.textContent = label + " · " + deadline +
        (gap ? " · " + interval + (gap > 0 ? " before" : " after") + " the " + snapshot.label + " median" : " · coincides with the " + snapshot.label + " median");
    }
    row.append(name, track, detail);
    if (evidence.length) {
      const sources = document.createElement("details");
      sources.className = "timeline-evidence";
      const summary = document.createElement("summary");
      summary.textContent = "View evidence";
      const list = document.createElement("ul");
      list.className = "signals";
      for (const entry of evidence) {
        const item = document.createElement("li");
        addLink(item, entry.label, entry.url);
        item.append(" · " + (entry.deadlineLabel && entry.deadlineLabel !== entry.date
          ? entry.deadlineLabel : formatDay(entry.date)));
        const scope = entry.scope || entry.claim;
        if (scope) {
          const note = document.createElement("small");
          note.textContent = scope;
          item.append(note);
        }
        list.append(item);
      }
      sources.append(summary, list);
      row.append(sources);
    }
    rows.append(row);
  }

  byId("readiness-forecast-dates").textContent = snapshot.label + " · Forecast from " + formatDay(snapshot.asOf) +
    " UTC · P10 " + formatDay(snapshot.quantiles[10]) + " · P50 " + formatDay(snapshot.quantiles[50]) +
    " · P90 " + formatDay(snapshot.quantiles[90]);
  byId("readiness-timeline").hidden = false;
}

async function loadReadiness(projects = {}) {
  const status = byId("readiness-status");
  const cards = byId("readiness-cards");
  try {
    const response = await fetch("data/readiness.json", { cache: "no-cache" });
    if (!response.ok) throw new Error("Readiness request failed");
    const data = await response.json();
    for (const base of data.domains) {
      const tracked = Object.hasOwn(projects, base.tracker) ? projects[base.tracker] : null;
      const domain = tracked?.verifiedOn ? {
        ...base, ...tracked, verifiedChecks: { ...tracked.verifiedChecks },
      } : base;
      if (tracked?.liveKeyAgreement && base.verifiedChecks?.uptake) {
        domain.verifiedChecks.uptake = base.verifiedChecks.uptake;
      }
      const card = document.createElement("article");
      card.className = "readiness-card";
      const heading = document.createElement("div");
      heading.className = "readiness-card-heading";
      const title = document.createElement("h3");
      title.textContent = domain.name;
      const scope = document.createElement("p");
      scope.className = "readiness-scope";
      scope.textContent = domain.scope;
      const phase = data.rubric[domain.stage];
      const checks = Object.entries(phase?.checks || {});
      const verified = domain.verifiedChecks || {};
      const total = checks.filter(([key]) => Object.hasOwn(verified, key) && verified[key]).length;
      const percent = checks.length ? Math.round(100 * total / checks.length) : null;
      const number = document.createElement("strong");
      number.className = "readiness-value";
      number.textContent = percent === null ? "Unknown" : percent + "%";
      heading.append(title, number);

      const stages = document.createElement("ol");
      stages.className = "readiness-stages";
      for (const [key, item] of Object.entries(data.rubric)) {
        const stage = document.createElement("li");
        stage.textContent = item.label;
        if (domain.stage === key) stage.setAttribute("aria-current", "step");
        stages.append(stage);
      }

      const bar = document.createElement("progress");
      bar.className = "readiness-meter";
      bar.max = 100;
      bar.hidden = percent === null;
      if (percent !== null) bar.value = percent;
      bar.setAttribute("aria-label", domain.name + " · " + (phase?.label || "Unknown stage") + " checklist progress");

      const details = document.createElement("details");
      details.className = "readiness-details";
      const summary = document.createElement("summary");
      summary.textContent = phase ? "Evidence · " + total + " of " + checks.length + " checks" : "Evidence";
      details.append(summary);
      const checklist = document.createElement("ul");
      checklist.className = "readiness-checklist";
      for (const [key, label] of checks) {
        const item = document.createElement("li");
        const evidence = Object.hasOwn(verified, key) && verified[key];
        const title = document.createElement("strong");
        title.textContent = label;
        const explanation = document.createElement("span");
        explanation.textContent = evidence || "Not yet documented for this scope.";
        item.append(title, explanation);
        item.dataset.verified = String(Boolean(evidence));
        checklist.append(item);
      }

      const observation = document.createElement("p");
      observation.className = "readiness-observation";
      observation.textContent = [domain.observed, domain.observedScope, domain.observedAt].filter(Boolean).join(" · ");
      const limit = document.createElement("p");
      limit.className = "readiness-limit info-note";
      limit.textContent = domain.limit;
      details.append(checklist);
      if (tracked?.verifiedOn && tracked.url) addLink(details, tracked.source, tracked.url);
      if (!tracked?.verifiedOn || base.tracker !== "bitcoin-bip360") {
        details.append(observation);
        if (base.url) addLink(details, base.source, base.url);
      }
      details.append(limit);
      card.append(heading, scope);
      if (domain.cryptography?.length) {
        const technologies = document.createElement("ul");
        technologies.className = "readiness-crypto";
        technologies.setAttribute("aria-label", "Cryptographic standards and algorithms");
        for (const { label, role, url } of domain.cryptography) {
          const item = document.createElement("li");
          addLink(item, label, url);
          const context = document.createElement("small");
          context.textContent = role;
          item.append(context);
          technologies.append(item);
        }
        card.append(technologies);
      }
      card.append(stages, bar);
      if (base.tracker) {
        const trackerStatus = document.createElement("p");
        trackerStatus.className = "info-note";
        const lastVerified = tracked?.verifiedOn ? "Last verified " + formatDay(tracked.verifiedOn) + " UTC."
          : "Showing the reviewed snapshot.";
        const status = tracked?.status === "unavailable"
          ? "Source unavailable on " + formatDay(tracked.checkedOn) + " UTC. " + lastVerified
          : tracked?.verifiedOn ? lastVerified : "Automatic source check pending. " + lastVerified;
        trackerStatus.textContent = [tracked?.summary, status].filter(Boolean).join(" ");
        card.append(trackerStatus);
      }
      card.append(details);
      cards.append(card);
    }
    status.textContent = "Each documented check counts equally within its stage. Reviewed baseline " + formatDay(data.reviewedOn) + ".";
    return data;
  } catch (error) {
    status.textContent = "Readiness milestones unavailable.";
    console.error(error);
  }
}

async function load() {
  let readiness;
  try {
    const response = await fetch("data/forecast.json", { cache: "no-cache" });
    if (!response.ok) throw new Error("Forecast request failed");
    const snapshot = await response.json();
    readiness = loadReadiness(snapshot.projectReadiness);
    const rsa = { ...snapshot, label: "RSA‑2048", definition: "Break an RSA‑2048 key within 24 hours." };
    const targets = [rsa];
    if (snapshot.p256) targets.push({
      ...snapshot.p256, label: "ECC · NIST P‑256", readinessTargets: snapshot.readinessTargets,
      definition: "Recover a NIST P‑256 private key from its public key within 24 hours.",
      caveat: "Exploratory scenario based on a 2020 study. Which benchmark is reached first depends on the assumed hardware.",
    });
    showEvidence(snapshot);
    for (const id of ["forecast", "distribution", "movement", "evidence"]) byId(id).hidden = false;
    const setClock = setupClock(rsa);
    const setChart = setupChart(rsa);
    const controls = byId("forecast-targets");
    let active;

    function select(target, selected) {
      active = target;
      for (const button of controls.children) button.setAttribute("aria-pressed", String(button === selected));
      byId("forecast-definition").textContent = target.definition;
      byId("forecast-caveat").textContent = target.caveat || "";
      byId("forecast-caveat").hidden = !target.caveat;
      byId("curve-scope").textContent = "Chance of meeting the " + target.label + " benchmark by each date.";
      setClock(target);
      setChart(target);
      showMovement(target);
      readiness.then((data) => {
        if (data && active === target) showReadinessTimeline(data.domains, data.authorityTargets || {}, target);
      });
    }

    for (const target of targets) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "forecast-choice";
      const name = document.createElement("strong");
      name.textContent = target.label;
      const median = document.createElement("small");
      median.textContent = "Median · " + formatDay(target.quantiles[50]);
      button.append(name, median);
      button.addEventListener("click", () => select(target, button));
      controls.append(button);
    }
    select(rsa, controls.firstElementChild);
    const age = Date.now() - utc(snapshot.asOf);
    const state = !snapshot.trackingSince ? "Survey baseline" : age > 2 * dayMs ? "Update overdue" : "Forecast updated";
    byId("status").dataset.state = !snapshot.trackingSince ? "baseline" : age > 2 * dayMs ? "overdue" : "current";
    byId("status").textContent = state + " · " + formatDay(snapshot.asOf) + " UTC";
    return snapshot;
  } catch (error) {
    if (!readiness) loadReadiness();
    byId("status").dataset.state = "error";
    byId("status").textContent = "Forecast unavailable. Reload to try again.";
    console.error(error);
  }
}

function observePanelEntrances() {
  if (!matchMedia("(prefers-reduced-motion: no-preference)").matches ||
      !("IntersectionObserver" in window)) return;

  const observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("panel-entered");
      observer.unobserve(entry.target);
    }
  }, { threshold: 0.08 });

  document.querySelectorAll(".panel").forEach((panel) => observer.observe(panel));
}

observePanelEntrances();
load();
