(function () {
  "use strict";

  const SDK = window.__HERMES_PLUGIN_SDK__;
  const registry = window.__HERMES_PLUGINS__;
  if (!SDK || !registry) return;

  const React = SDK.React;
  const h = React.createElement;
  const { useState, useEffect, useCallback } = SDK.hooks;
  const api = "/api/plugins/hermes-job-search";

  const STATUSES = ["saved", "draft", "applied", "interview", "offer", "rejected", "withdrawn"];
  const STATUS_LABEL = {
    saved: "gemerkt", draft: "Entwurf", applied: "beworben", interview: "Gespräch",
    offer: "Angebot", rejected: "abgelehnt", withdrawn: "zurückgezogen",
  };
  const VERDICT_LABEL = { apply: "bewerben", consider: "prüfen", skip: "skip" };
  const DRAFT_STATUS_LABEL = {
    draft: "Entwurf", approved: "freigegeben", sent: "gesendet", failed: "Fehler",
  };

  async function apiGet(path) {
    const res = await SDK.authedFetch(api + path);
    if (!res.ok) throw new Error(path + ": " + res.status);
    return res.json();
  }

  async function apiPost(path, body, method) {
    const res = await SDK.authedFetch(api + path, {
      method: method || "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    if (!res.ok) {
      let detail = "";
      try { detail = (await res.json()).detail || ""; } catch (_) { /* ignore */ }
      throw new Error(detail || path + ": " + res.status);
    }
    return res.json();
  }

  const SRC_LABEL = {
    greenhouse: "Greenhouse", ashby: "Ashby", lever: "Lever", smartrecruiters: "SmartRecruiters",
    personio: "Personio", recruitee: "Recruitee", arbeitsagentur: "Bundesagentur",
    arbeitnow: "Arbeitnow", remoteok: "Remote OK", remotive: "Remotive", jobicy: "Jobicy",
    weworkremotely: "We Work Remotely", themuse: "The Muse", himalayas: "Himalayas",
    freehire: "FreeHire", adzuna: "Adzuna", jsearch: "JSearch (Google Jobs)",
  };

  function setStandortOption(markdown, key, value) {
    const lines = String(markdown || "").split("\n");
    const headRe = /^##\s+(standorte|locations)\s*$/i;
    let start = -1;
    for (let i = 0; i < lines.length; i++) {
      if (headRe.test(lines[i].trim())) { start = i; break; }
    }
    const entry = "- " + key + ": " + value;
    if (start === -1) {
      const base = String(markdown || "").replace(/\s*$/, "");
      return (base ? base + "\n\n" : "") + "## Standorte\n" + entry + "\n";
    }
    let end = lines.length;
    for (let i = start + 1; i < lines.length; i++) {
      if (/^#{1,2}\s+/.test(lines[i].trim())) { end = i; break; }
    }
    const keyRe = new RegExp("^\\s*-?\\s*" + key + "\\s*:", "i");
    let idx = -1;
    for (let i = start + 1; i < end; i++) {
      if (keyRe.test(lines[i])) { idx = i; break; }
    }
    if (idx >= 0) lines[idx] = entry;
    else lines.splice(end, 0, entry);
    return lines.join("\n");
  }

  function profileCenter(markdown) {
    const md = String(markdown || "");
    const um = /^\s*-\s*umkreis\s*:\s*\d+\s*(?:km)?\s*(?:um|ab|von)\s+([^\n]+)/im.exec(md);
    if (um) return um[1].trim();
    const lines = md.split("\n");
    let inLoc = false;
    let first = "";
    let ort = "";
    for (let i = 0; i < lines.length; i++) {
      const t = lines[i].trim();
      if (/^#{1,2}\s+/.test(t)) {
        inLoc = /^##\s+(standorte|locations)\s*$/i.test(t);
        continue;
      }
      if (!ort) {
        const mo = /^-\s*Ort\s*:\s*(.+)$/i.exec(t);
        if (mo) ort = mo[1].trim();
      }
      if (inLoc && /^[-*]\s+/.test(t)) {
        const body = t.replace(/^[-*]\s+/, "").trim();
        if (body && !/^[A-Za-zÄÖÜäöüß ]+\s*:/.test(body)) { first = body; break; }
      }
    }
    return first || ort || "";
  }

  function ScoreBadge(props) {
    const score = props.score;
    if (score === null || score === undefined) {
      return h("span", { className: "js-badge js-badge-muted" }, "–");
    }
    const cls = score >= 4 ? "js-badge-high" : score >= 3 ? "js-badge-mid" : "js-badge-low";
    return h("span", { className: "js-badge " + cls }, score.toFixed(1));
  }

  function StatCard(props) {
    return h("div", { className: "js-card" }, [
      h("div", { className: "js-card-label", key: "l" }, props.label),
      h("div", { className: "js-card-value", key: "v" }, String(props.value)),
      props.hint ? h("div", { className: "js-card-hint", key: "h" }, props.hint) : null,
    ]);
  }

  function RetroApply(props) {
    const job = props.job;
    const [day, setDay] = useState("");
    if (job.application_status === "applied") return null;
    return h("span", { className: "js-retro" }, [
      h("input", {
        type: "date", key: "d", className: "js-input js-input-date", value: day,
        max: new Date().toISOString().slice(0, 10), disabled: props.busy, title: "Datum der Bewerbung",
        onChange: function (ev) { setDay(ev.target.value); },
      }),
      h("button", {
        key: "b", className: "js-btn", disabled: props.busy,
        title: "Bereits versendete Bewerbung mit Datum im Tracker nachtragen",
        onClick: function () { props.onApply(job, day); },
      }, "Bereits beworben nachtragen"),
    ]);
  }

  function JobRow(props) {
    const job = props.job;
    const open = props.open;
    const detail = props.detail;
    const status = job.application_status || "";
    return h("div", { className: "js-job" + (open ? " js-job-open" : "") }, [
      h("div", {
        className: "js-job-head", key: "head",
        onClick: props.onToggle,
      }, [
        h(ScoreBadge, { score: job.score, key: "score" }),
        h("div", { className: "js-job-main", key: "main" }, [
          h("div", { className: "js-job-title", key: "t" }, job.title || "(ohne Titel)"),
          h("div", { className: "js-job-meta", key: "m" },
            [job.company, job.location, job.source, job.posted_at,
             job.variant_count ? "+" + job.variant_count + " Varianten" : ""].filter(Boolean).join(" · ")),
        ]),
        status ? h("span", { className: "js-status js-status-" + status, key: "status" },
          STATUS_LABEL[status] || status) : null,
        h("span", { className: "js-caret", key: "c" }, open ? "▾" : "▸"),
      ]),
      open ? h("div", { className: "js-job-detail", key: "detail" }, detail ? [
        h("div", { className: "js-detail-row", key: "reasons" }, [
          h("strong", { key: "t" }, "Gründe: "),
          h("span", { key: "v" }, (job.reasons || []).join(" · ") || "–"),
        ]),
        (job.gaps || []).length ? h("div", { className: "js-detail-row", key: "gaps" }, [
          h("strong", { key: "t" }, "Lücken: "),
          ...job.gaps.map(function (g, i) {
            return h("span", { className: "js-chip", key: i }, g);
          }),
        ]) : null,
        h("div", { className: "js-detail-row", key: "scorer" },
          "Bewertung: " + (job.scorer || "-") + " · " + (job.scored_at || "")),
        (detail.variants && detail.variants.length) ? h("div", { className: "js-detail-row", key: "variants" }, [
          h("strong", { key: "t" }, "Varianten (" + detail.variants.length + "): "),
          ...detail.variants.map(function (v, i) {
            const label = [v.source, v.title, v.location].filter(Boolean).join(" · ") || v.url;
            return v.url
              ? h("a", { key: i, className: "js-link", href: v.url, target: "_blank", rel: "noreferrer" },
                (v.source || "Quelle") + " ↗")
              : h("span", { key: i, className: "js-muted" }, label);
          }),
        ]) : null,
        h("pre", { className: "js-desc", key: "desc" }, detail.description || "(keine Beschreibung gespeichert)"),
        h("div", { className: "js-actions", key: "actions" }, [
          h("select", {
            className: "js-select", key: "status",
            value: status || "",
            onChange: function (e) {
              if (e.target.value) props.onStatus(job, e.target.value);
            },
          }, [
            h("option", { value: "", key: "none" }, "Status setzen …"),
            ...STATUSES.map(function (s) {
              return h("option", { value: s, key: s }, STATUS_LABEL[s]);
            }),
          ]),
          job.url ? h("a", {
            className: "js-link", key: "link", href: job.url, target: "_blank", rel: "noreferrer",
          }, "Original öffnen ↗") : null,
          h("button", {
            className: "js-btn js-btn-primary", key: "docs", disabled: props.docsBusy,
            onClick: function () { props.onDocs(job); },
          }, detail.cover_letter_requested ? "Lebenslauf + Anschreiben erzeugen" : "Lebenslauf erzeugen"),
          h("button", {
            className: "js-btn", key: "draft", disabled: props.docsBusy,
            onClick: function () { props.onCreateDraft(job); },
          }, "Bewerbungsentwurf anlegen →"),
          h(RetroApply, {
            key: "retro", job: job, busy: props.docsBusy,
            onApply: function (j, day) { props.onRetroApply(j, day); },
          }),
        ]),
        props.docs ? h("div", { className: "js-detail-row", key: "docs" }, [
          h("strong", { key: "t" }, "Dokumente: "),
          h("span", { key: "f", className: "js-muted" }, props.docs.folder),
          props.docs.cover_letter
            ? h("div", { key: "l" }, "Anschreiben: " + (props.docs.cover_letter.pdf || ""))
            : h("div", { key: "l", className: "js-muted" }, "Kein Anschreiben erzeugt (Anzeige verlangt keines)."),
        ]) : null,
      ] : h("div", { className: "js-muted", key: "loading" }, "lade Beschreibung …")) : null,
    ]);
  }

  function JobSearchApp() {
    const [overview, setOverview] = useState(null);
    const [jobs, setJobs] = useState([]);
    const [filter, setFilter] = useState("all");
    const [searchText, setSearchText] = useState("");
    const [query, setQuery] = useState("");
    const [tab, setTab] = useState("jobs");
    const [openId, setOpenId] = useState(null);
    const [details, setDetails] = useState({});
    const [docResults, setDocResults] = useState({});
    const [docsBusy, setDocsBusy] = useState(false);
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const [flash, setFlash] = useState("");
    const [profileMd, setProfileMd] = useState(null);
    const [profileDirty, setProfileDirty] = useState(false);
    const [profileHints, setProfileHints] = useState([]);
    const [profileSuggestions, setProfileSuggestions] = useState([]);
    const [cvBusy, setCvBusy] = useState(false);
    const [draftsInfo, setDraftsInfo] = useState(null);
    const [openDrafts, setOpenDrafts] = useState({});
    const [draftEdits, setDraftEdits] = useState({});
    const [draftBusy, setDraftBusy] = useState(false);
    const [creds, setCreds] = useState(null);
    const [keyInputs, setKeyInputs] = useState({});
    const [excludeAgencies, setExcludeAgencies] = useState(false);
    const [smtpInfo, setSmtpInfo] = useState(null);
    const [smtpForm, setSmtpForm] = useState({});
    const [smtpBusy, setSmtpBusy] = useState(false);
    const [smtpMsg, setSmtpMsg] = useState("");
    const [oauthInfo, setOauthInfo] = useState(null);
    const [oauthForm, setOauthForm] = useState({});
    const [oauthPending, setOauthPending] = useState(null);
    const [oauthBusy, setOauthBusy] = useState(false);
    const [oauthMsg, setOauthMsg] = useState("");

    const refresh = useCallback(async function () {
      try {
        const [ov, list] = await Promise.all([
          apiGet("/overview"),
          apiGet("/jobs?limit=200" + (filter === "apply" ? "&min_score=4" :
            filter === "consider" ? "&min_score=3" : filter === "unscored" ? "&unscored=true" : "") +
            (query ? "&q=" + encodeURIComponent(query) : "")),
        ]);
        setOverview(ov);
        setJobs(list.jobs || []);
        setExcludeAgencies(!!list.exclude_agencies);
        setError("");
      } catch (e) {
        setError(String(e.message || e));
      }
    }, [filter, query]);

    useEffect(function () {
      const t = window.setTimeout(function () { setQuery(searchText.trim()); }, 250);
      return function () { window.clearTimeout(t); };
    }, [searchText]);

    useEffect(function () {
      refresh();
      const timer = window.setInterval(function () {
        if (!document.hidden) refresh();
      }, 15000);
      return function () { window.clearInterval(timer); };
    }, [refresh]);

    const toggle = useCallback(async function (job) {
      if (openId === job.id) { setOpenId(null); return; }
      setOpenId(job.id);
      if (!details[job.id]) {
        try {
          const detail = await apiGet("/job/" + job.id);
          setDetails(function (prev) {
            const next = Object.assign({}, prev);
            next[job.id] = detail;
            return next;
          });
        } catch (e) { setError(String(e.message || e)); }
      }
    }, [openId, details]);

    const track = useCallback(async function (job, status) {
      setBusy(true);
      try {
        await apiPost("/track", { job_id: job.id, status: status });
        setFlash("Status gesetzt: " + (STATUS_LABEL[status] || status));
        await refresh();
      } catch (e) {
        setError(String(e.message || e));
      } finally {
        setBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [refresh]);

    const trackApplied = useCallback(async function (job, day) {
      setBusy(true);
      try {
        const payload = { status: "applied" };
        if (day) payload.applied_at = day;
        if (job.application_id) payload.application_id = job.application_id;
        else payload.job_id = job.id;
        await apiPost("/track", payload);
        setFlash("Bewerbung nachgetragen" + (day ? " am " + day : ""));
        await refresh();
      } catch (e) {
        setError(String(e.message || e));
      } finally {
        setBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [refresh]);

    const updateApp = useCallback(async function (app, status, notes) {
      setBusy(true);
      try {
        await apiPost("/track", { application_id: app.id, status: status, notes: notes });
        await refresh();
      } catch (e) {
        setError(String(e.message || e));
      } finally { setBusy(false); }
    }, [refresh]);

    const generateDocs = useCallback(async function (job) {
      setDocsBusy(true);
      try {
        const res = await apiPost("/job/" + job.id + "/documents", {});
        setDocResults(function (prev) {
          const next = Object.assign({}, prev);
          next[job.id] = res;
          return next;
        });
        setFlash(res.cover_letter ? "Lebenslauf + Anschreiben erzeugt" : "Lebenslauf erzeugt (kein Anschreiben verlangt)");
        await refresh();
      } catch (e) {
        setError(String(e.message || e));
      } finally {
        setDocsBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [refresh]);

    const scan = useCallback(async function (source) {
      setBusy(true);
      setFlash("Scan läuft …");
      try {
        const report = await apiPost("/scan" + (source ? "?source=" + source : ""), {});
        setFlash("Scan fertig: " + report.new + " neu, " + report.scored + " bewertet" +
          (report.errors && report.errors.length ? ", " + report.errors.length + " Fehler" : ""));
        await refresh();
      } catch (e) {
        setError(String(e.message || e));
      } finally { setBusy(false); }
    }, [refresh]);

    const toggleSource = useCallback(async function (name, enabled) {
      setBusy(true);
      try {
        await apiPost("/sources/" + encodeURIComponent(name) + "/enabled", { enabled: enabled });
        setFlash((SRC_LABEL[name] || name) + (enabled ? " eingeschaltet" : " ausgeschaltet"));
        await refresh();
      } catch (e) {
        setError(String(e.message || e));
      } finally { setBusy(false); }
    }, [refresh]);

    const loadProfile = useCallback(async function () {
      try {
        const res = await apiGet("/profile");
        setProfileMd(function (prev) {
          return prev === null ? (res.markdown || "") : prev;
        });
        setProfileSuggestions(res.suggestions || []);
        setError("");
      } catch (e) { setError(String(e.message || e)); }
    }, []);

    const discardProfile = useCallback(function () {
      setProfileDirty(false);
      setProfileHints([]);
      setProfileMd(null);
      loadProfile();
    }, [loadProfile]);

    const saveProfile = useCallback(async function () {
      setBusy(true);
      try {
        await apiPost("/profile", { markdown: profileMd || "" }, "PUT");
        setProfileDirty(false);
        setProfileHints([]);
        setFlash("Profil gespeichert");
        await loadProfile();
        await refresh();
      } catch (e) {
        setError(String(e.message || e));
      } finally {
        setBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [profileMd, loadProfile, refresh]);

    const uploadCv = useCallback(async function (file) {
      setCvBusy(true);
      setError("");
      try {
        const buf = await file.arrayBuffer();
        const res = await SDK.authedFetch(api + "/profile/cv?filename=" + encodeURIComponent(file.name), {
          method: "POST",
          headers: { "Content-Type": file.type || "application/octet-stream" },
          body: buf,
        });
        if (!res.ok) {
          let detail = "";
          try { detail = (await res.json()).detail || ""; } catch (_) { /* ignore */ }
          throw new Error(detail || "Upload fehlgeschlagen: " + res.status);
        }
        const data = await res.json();
        setProfileMd(data.draft || "");
        setProfileDirty(true);
        setProfileHints(data.hints || []);
        setProfileSuggestions([]);
        setFlash("Entwurf aus „" + file.name + "“ geladen – prüfen und speichern");
      } catch (e) {
        setError(String(e.message || e));
      } finally {
        setCvBusy(false);
        window.setTimeout(function () { setFlash(""); }, 5000);
      }
    }, []);

    useEffect(function () {
      if (tab === "profile") loadProfile();
    }, [tab, loadProfile]);

    const loadDrafts = useCallback(async function () {
      try {
        const res = await apiGet("/drafts");
        setDraftsInfo(res);
        setError("");
      } catch (e) { setError(String(e.message || e)); }
    }, []);

    const toggleAgencies = useCallback(async function (checked) {
      setBusy(true);
      try {
        await apiPost("/filters/agencies", { enabled: checked });
        setExcludeAgencies(checked);
        setFlash(checked ? "Vermittler/Zeitarbeit werden ausgeblendet (auch bei künftigen Scans)"
          : "Vermittler/Zeitarbeit werden wieder angezeigt");
        await refresh();
      } catch (e) { setError(String(e.message || e)); }
      finally {
        setBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [refresh]);

    const loadSmtp = useCallback(async function () {
      try {
        const s = await apiGet("/smtp");
        setSmtpInfo(s);
        setSmtpForm({
          host: s.host || "", port: String(s.port || 587), username: s.username || "",
          password: "", from_addr: s.from_addr || "",
          starttls: !!s.starttls, ssl: !!s.ssl,
        });
      } catch (e) { setError(String(e.message || e)); }
    }, []);

    const loadOauth = useCallback(async function () {
      try {
        const s = await apiGet("/oauth/microsoft/status");
        setOauthInfo(s);
        setOauthForm(function (prev) {
          return {
            client_id: (prev && prev.client_id) || s.client_id || "",
            tenant: (prev && prev.tenant) || s.tenant || "consumers",
          };
        });
      } catch (e) { setError(String(e.message || e)); }
    }, []);

    useEffect(function () {
      if (tab === "drafts") { loadDrafts(); loadSmtp(); loadOauth(); }
    }, [tab, loadDrafts, loadSmtp, loadOauth]);

    const editSmtp = useCallback(function (field, value) {
      setSmtpForm(function (prev) { return Object.assign({}, prev, { [field]: value }); });
    }, []);

    const saveSmtp = useCallback(async function () {
      setSmtpBusy(true);
      setSmtpMsg("");
      try {
        const payload = {
          host: String(smtpForm.host || "").trim(),
          port: Number(smtpForm.port || 587),
          username: String(smtpForm.username || "").trim(),
          from_addr: String(smtpForm.from_addr || "").trim(),
          starttls: !!smtpForm.starttls,
          ssl: !!smtpForm.ssl,
        };
        if (String(smtpForm.password || "").length) payload.password = smtpForm.password;
        const res = await apiPost("/smtp", payload);
        setSmtpMsg(res.configured ? "Gespeichert – SMTP ist eingerichtet." : (res.detail || "Gespeichert."));
        await loadDrafts();
        await loadSmtp();
      } catch (e) { setSmtpMsg("Fehler: " + String(e.message || e)); }
      finally { setSmtpBusy(false); }
    }, [smtpForm, loadDrafts, loadSmtp]);

    const testSmtp = useCallback(async function () {
      setSmtpBusy(true);
      setSmtpMsg("teste Verbindung …");
      try {
        const res = await apiPost("/smtp/test", {});
        setSmtpMsg(res.detail || "Verbindung OK.");
      } catch (e) { setSmtpMsg("Fehler: " + String(e.message || e)); }
      finally { setSmtpBusy(false); }
    }, []);

    const editOauth = useCallback(function (field, value) {
      setOauthForm(function (prev) { return Object.assign({}, prev, { [field]: value }); });
    }, []);

    const saveOauth = useCallback(async function () {
      setOauthBusy(true);
      setOauthMsg("");
      try {
        const res = await apiPost("/oauth/microsoft/config", {
          client_id: String(oauthForm.client_id || "").trim(),
          tenant: String(oauthForm.tenant || "consumers").trim() || "consumers",
        });
        setOauthInfo(res);
        setOauthMsg(res.configured ? "Client-ID gespeichert." : (res.detail || "Gespeichert."));
      } catch (e) { setOauthMsg("Fehler: " + String(e.message || e)); }
      finally { setOauthBusy(false); }
    }, [oauthForm]);

    const startOauth = useCallback(async function () {
      setOauthBusy(true);
      setOauthMsg("");
      try {
        const res = await apiPost("/oauth/microsoft/device", {
          client_id: String(oauthForm.client_id || "").trim(),
          tenant: String(oauthForm.tenant || "consumers").trim() || "consumers",
        });
        setOauthPending(res);
        await loadOauth();
        setOauthMsg("Code im Browser bestätigen: " + res.user_code + " auf " + res.verification_uri);
      } catch (e) { setOauthMsg("Fehler: " + String(e.message || e)); }
      finally { setOauthBusy(false); }
    }, [oauthForm, loadOauth]);

    const pollOauth = useCallback(async function () {
      try {
        const res = await apiPost("/oauth/microsoft/poll", {});
        if (res.connected) {
          setOauthPending(null);
          setOauthInfo(res);
          setOauthMsg("Mit Microsoft verbunden" + (res.account ? " als " + res.account : "") + ".");
          await loadDrafts();
        } else if (res.pending) {
          setOauthPending(function (prev) {
            if (!prev) return prev;
            const nextInterval = Number(res.interval || prev.interval);
            if (nextInterval === Number(prev.interval)) return prev;
            return Object.assign({}, prev, { interval: nextInterval });
          });
        }
      } catch (e) { setOauthPending(null); setOauthMsg("Fehler: " + String(e.message || e)); }
    }, [loadDrafts]);

    useEffect(function () {
      if (tab !== "drafts" || !oauthPending) return undefined;
      const ms = Math.max(5, Number(oauthPending.interval || 5)) * 1000;
      const timer = window.setInterval(function () { pollOauth(); }, ms);
      return function () { window.clearInterval(timer); };
    }, [tab, oauthPending, pollOauth]);

    const cancelOauth = useCallback(function () {
      setOauthPending(null);
      setOauthMsg("Anmeldung abgebrochen – bei Bedarf neu starten.");
    }, []);

    const disconnectOauth = useCallback(async function () {
      setOauthBusy(true);
      setOauthMsg("");
      try {
        const res = await apiPost("/oauth/microsoft/disconnect", {});
        setOauthInfo(res);
        setOauthPending(null);
        setOauthMsg("Microsoft-Anmeldung getrennt.");
        await loadDrafts();
      } catch (e) { setOauthMsg("Fehler: " + String(e.message || e)); }
      finally { setOauthBusy(false); }
    }, [loadDrafts]);

    const loadCreds = useCallback(async function () {
      try {
        const res = await apiGet("/sources/credentials");
        setCreds(res.sources || {});
      } catch (e) { setError(String(e.message || e)); }
    }, []);

    useEffect(function () {
      if (tab === "scan") loadCreds();
    }, [tab, loadCreds]);

    const editKey = useCallback(function (name, field, value) {
      setKeyInputs(function (prev) {
        const next = Object.assign({}, prev);
        next[name] = Object.assign({}, prev[name] || {}, { [field]: value });
        return next;
      });
    }, []);

    const saveKeys = useCallback(async function (name) {
      const entered = keyInputs[name] || {};
      const payload = {};
      Object.keys(entered).forEach(function (k) {
        const v = String(entered[k] || "").trim();
        if (v) payload[k] = v;
      });
      if (name === "jsearch" && creds && creds.jsearch) {
        payload.host = (entered.host || creds.jsearch.host || "openwebninja");
      }
      if (Object.keys(payload).length === 0) { setError("Keine Eingabe – bitte Schlüssel eintragen."); return; }
      setBusy(true);
      try {
        await apiPost("/sources/" + encodeURIComponent(name) + "/keys", payload);
        setKeyInputs(function (prev) { const next = Object.assign({}, prev); delete next[name]; return next; });
        setFlash("API-Schlüssel gespeichert für " + (SRC_LABEL[name] || name));
        await loadCreds();
        await refresh();
      } catch (e) { setError(String(e.message || e)); }
      finally {
        setBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [keyInputs, creds, loadCreds, refresh]);

    const editDraft = useCallback(function (id, field, value) {
      setDraftEdits(function (prev) {
        const next = Object.assign({}, prev);
        next[id] = Object.assign({}, prev[id] || {}, { [field]: value });
        return next;
      });
    }, []);

    const clearDraftEdit = function (id) {
      setDraftEdits(function (prev) {
        const next = Object.assign({}, prev);
        delete next[id];
        return next;
      });
    };

    const saveDraft = useCallback(async function (d) {
      const e = draftEdits[d.id] || {};
      setDraftBusy(true);
      try {
        await apiPost("/drafts/" + d.id, {
          to_addr: e.to_addr !== undefined ? e.to_addr : d.to_addr,
          subject: e.subject !== undefined ? e.subject : d.subject,
          body: e.body !== undefined ? e.body : d.body,
        }, "PATCH");
        clearDraftEdit(d.id);
        setFlash("Entwurf gespeichert");
        await loadDrafts();
      } catch (err) { setError(String(err.message || err)); }
      finally {
        setDraftBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [draftEdits, loadDrafts]);

    const approveDraft = useCallback(async function (d) {
      setDraftBusy(true);
      try {
        const res = await apiPost("/drafts/" + d.id + "/approve", {});
        if (res.send_error) {
          setError(res.send_error);
          setFlash(res.status === "sent" ? "Freigegeben und gesendet" : "Freigegeben (Versand ausstehend)");
        } else if (res.status === "sent") {
          setFlash("Freigegeben und gesendet");
        } else if (res.status === "failed") {
          setError(res.error || "Versand fehlgeschlagen");
        } else {
          setFlash("Freigegeben – bereit zum Senden");
        }
        await loadDrafts();
        await refresh();
      } catch (err) { setError(String(err.message || err)); }
      finally {
        setDraftBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [loadDrafts, refresh]);

    const sendDraft = useCallback(async function (d) {
      const to = (draftEdits[d.id] && draftEdits[d.id].to_addr !== undefined)
        ? draftEdits[d.id].to_addr : d.to_addr;
      if (!window.confirm("Bewerbung jetzt per E-Mail an " + (to || "(keine Adresse)") + " senden?")) return;
      setDraftBusy(true);
      try {
        await apiPost("/drafts/" + d.id + "/send", {});
        setFlash("Bewerbung gesendet an " + (to || ""));
        await loadDrafts();
        await refresh();
      } catch (err) { setError(String(err.message || err)); }
      finally {
        setDraftBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [draftEdits, loadDrafts, refresh]);

    const regenerateDraft = useCallback(async function (d) {
      setDraftBusy(true);
      try {
        await apiPost("/drafts/" + d.id + "/regenerate", {});
        clearDraftEdit(d.id);
        setFlash("Lebenslauf, Anschreiben und E-Mail neu erzeugt");
        await loadDrafts();
      } catch (err) { setError(String(err.message || err)); }
      finally {
        setDraftBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [loadDrafts]);

    const toggleDraft = useCallback(function (id) {
      setOpenDrafts(function (prev) {
        const next = Object.assign({}, prev);
        if (next[id]) delete next[id]; else next[id] = true;
        return next;
      });
    }, []);

    const createDraftFromJob = useCallback(async function (job) {
      setDraftBusy(true);
      try {
        const created = await apiPost("/drafts", { job_id: job.id });
        setTab("drafts");
        if (created && created.id != null) {
          setOpenDrafts(function (prev) {
            const next = Object.assign({}, prev);
            next[created.id] = true;
            return next;
          });
        }
        clearDraftEdit((draftsInfo && draftsInfo.drafts || []).filter(function (d) { return d.job_id === job.id; }).map(function (d) { return d.id; })[0]);
        setFlash("Bewerbungsentwurf angelegt");
        await loadDrafts();
      } catch (err) { setError(String(err.message || err)); }
      finally {
        setDraftBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [loadDrafts, draftsInfo]);

    const toggleAutoSend = useCallback(async function (checked) {
      setDraftBusy(true);
      try {
        await apiPost("/drafts/settings", { auto_send_after_approve: checked });
        await loadDrafts();
      } catch (err) { setError(String(err.message || err)); }
      finally { setDraftBusy(false); }
    }, [loadDrafts]);

    const openDraftFile = useCallback(async function (d, name) {
      try {
        const res = await SDK.authedFetch(api + "/drafts/" + d.id + "/file/" + name);
        if (!res.ok) throw new Error("Datei nicht verfügbar (" + res.status + ")");
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        window.open(url, "_blank", "noopener");
        window.setTimeout(function () { URL.revokeObjectURL(url); }, 60000);
      } catch (err) { setError(String(err.message || err)); }
    }, []);

    const addSuggestion = useCallback(async function (keys) {
      if (profileDirty) {
        setError("Erst Profil speichern oder verwerfen, dann den Vorschlag ergänzen.");
        return;
      }
      setBusy(true);
      try {
        const res = await apiPost("/profile/suggestions", { keys: keys });
        setFlash("Ergänzt: " + (res.added || []).join(", "));
        setProfileMd(res.markdown || "");
        setProfileSuggestions(res.suggestions || []);
        await refresh();
      } catch (e) {
        setError(String(e.message || e));
      } finally {
        setBusy(false);
        window.setTimeout(function () { setFlash(""); }, 4000);
      }
    }, [profileDirty, refresh]);

    function renderProfile() {
      const textarea = h("textarea", {
        className: "js-textarea",
        spellCheck: false,
        value: profileMd === null ? "" : profileMd,
        disabled: busy || cvBusy,
        onChange: function (e) { setProfileMd(e.target.value); setProfileDirty(true); },
      });
      const setStandort = function (key, value) {
        setProfileMd(setStandortOption(profileMd || "", key, value));
        setProfileDirty(true);
      };
      const md = profileMd || "";
      const remoteFlag = /^\s*-\s*(?:remote|homeoffice)\s*:\s*(ja|yes|true|j|1)\s*$/im.test(md);
      const hybridFlag = /^\s*-\s*hybrid\s*:\s*(ja|yes|true|j|1)\s*$/im.test(md);
      const radiusMatch = /^\s*-\s*umkreis\s*:\s*(\d+)/im.exec(md);
      const center = profileCenter(md);
      const workModeRow = h("div", { className: "js-profile-actions", key: "workmode" }, [
        h("label", { className: "js-check", key: "remote" }, [
          h("input", {
            type: "checkbox", key: "i", checked: remoteFlag, disabled: busy || cvBusy,
            onChange: function (e) { setStandort("remote", e.target.checked ? "ja" : "nein"); },
          }),
          h("span", { key: "s" }, "Remote"),
        ]),
        h("label", { className: "js-check", key: "hybrid" }, [
          h("input", {
            type: "checkbox", key: "i", checked: hybridFlag, disabled: busy || cvBusy,
            onChange: function (e) { setStandort("hybrid", e.target.checked ? "ja" : "nein"); },
          }),
          h("span", { key: "s" }, "Hybrid"),
        ]),
        h("label", { className: "js-check", key: "radius" }, [
          h("span", { key: "s" }, "Umkreis"),
          h("input", {
            key: "i", className: "js-input js-input-num", type: "number", min: "0", max: "500",
            value: radiusMatch ? radiusMatch[1] : "", disabled: busy || cvBusy,
            onChange: function (e) {
              const v = String(e.target.value || "").replace(/[^\d]/g, "");
              setStandort("umkreis", center ? (v || "0") + " um " + center : (v || "0"));
            },
          }),
          h("span", { key: "u" }, "km " + (center ? "um " + center : "(kein Ort im Profil)")),
        ]),
      ]);
      return h("div", { className: "js-profile" }, [
        h("p", { className: "js-muted", key: "hint" },
          "Profil markdown (profile.md). Speichern validiert die Struktur; die vorige Fassung wird gesichert. " +
          "Lebenslauf hochladen (PDF/DOCX/TXT) erzeugt einen Entwurf, der vor dem Speichern zu prüfen ist."),
        workModeRow,
        h("div", { className: "js-profile-actions", key: "actions" }, [
          h("label", { className: "js-btn", key: "cv", htmlFor: "js-cv-file" },
            cvBusy ? "lese Lebenslauf …" : "Lebenslauf hochladen"),
          h("input", {
            key: "file", id: "js-cv-file", type: "file", style: { display: "none" },
            accept: ".pdf,.docx,.txt,.md,.rtf", disabled: busy || cvBusy,
            onChange: function (e) {
              const f = e.target.files && e.target.files[0];
              if (f) uploadCv(f);
              e.target.value = "";
            },
          }),
          h("button", {
            className: "js-btn js-btn-primary", key: "save", disabled: busy || cvBusy || !profileDirty,
            onClick: saveProfile,
          }, busy ? "speichere …" : "Profil speichern"),
          profileDirty ? h("button", {
            className: "js-btn", key: "discard", disabled: busy || cvBusy, onClick: discardProfile,
          }, "Verwerfen") : null,
        ]),
        (profileSuggestions.length && !profileDirty) ? h("div", { className: "js-suggest", key: "suggest" }, [
          h("span", { className: "js-muted", key: "t" }, "Häufig fehlend (typisch für den Beruf, selten im Lebenslauf) – klicken zum Ergänzen:"),
          h("div", { className: "js-profile-actions", key: "chips" },
            profileSuggestions.map(function (s) {
              return h("button", {
                key: s.key, className: "js-btn js-btn-primary",
                disabled: busy || cvBusy, title: s.why,
                onClick: function () { addSuggestion([s.key]); },
              }, "+ " + s.label);
            })),
        ]) : null,
        profileHints.length ? h("ul", { className: "js-callout", key: "hints" },
          profileHints.map(function (text, i) { return h("li", { key: i }, text); })) : null,
        textarea,
      ]);
    }

    function renderStats() {
      const s = overview ? overview.stats : null;
      if (!s) return null;
      const applyCount = (s.by_verdict && s.by_verdict.apply) || 0;
      return h("div", { className: "js-stats" }, [
        h(StatCard, { key: "a", label: "Stellen", value: s.jobs }),
        h(StatCard, { key: "b", label: "bewertet", value: s.scored }),
        h(StatCard, { key: "c", label: "Score ≥ 4", value: applyCount, hint: "priorisieren" }),
        h(StatCard, { key: "d", label: "Bewerbungen", value: s.applications }),
        h(StatCard, { key: "e", label: "Follow-ups fällig", value: s.due_followups }),
      ]);
    }

    function renderJobs() {
      if (!jobs.length) {
        return h("p", { className: "js-muted" }, "Keine Stellen gespeichert. Quelle konfigurieren und „Scan“ starten.");
      }
      return h("div", { className: "js-list" }, jobs.map(function (job) {
        return h(JobRow, {
          key: job.id, job: job, open: openId === job.id, detail: details[job.id],
          onToggle: function () { toggle(job); },
          onStatus: function (j, status) { track(j, status); },
          docs: docResults[job.id], docsBusy: docsBusy || draftBusy,
          onDocs: function (j) { generateDocs(j); },
          onCreateDraft: function (j) { createDraftFromJob(j); },
          onRetroApply: function (j, day) { trackApplied(j, day); },
        });
      }));
    }

    function renderDrafts() {
      const info = draftsInfo;
      if (!info) return h("p", { className: "js-muted" }, "lade Entwürfe …");
      const list = info.drafts || [];
      const candidates = info.candidates || [];
      const smtpOk = info.smtp && info.smtp.configured;
      const oauthOk = !!(oauthInfo && oauthInfo.connected);
      const autoSend = !!info.auto_send_after_approve;
      const sf = smtpForm || {};
      const of = oauthForm || {};
      function smtpField(field, label, type, placeholder) {
        return h("label", { className: "js-field", key: field }, [
          h("span", { key: "l" }, label),
          h("input", {
            key: "i", className: "js-input", type: type,
            value: sf[field] !== undefined ? sf[field] : "",
            placeholder: placeholder || "", disabled: smtpBusy,
            autoComplete: "off",
            onChange: function (ev) { editSmtp(field, ev.target.value); },
          }),
        ]);
      }
      function oauthField(field, label, type, placeholder) {
        return h("label", { className: "js-field", key: field }, [
          h("span", { key: "l" }, label),
          h("input", {
            key: "i", className: "js-input", type: type,
            value: of[field] !== undefined ? of[field] : "",
            placeholder: placeholder || "", disabled: oauthBusy || !!oauthPending,
            autoComplete: "off", spellCheck: false,
            onChange: function (ev) { editOauth(field, ev.target.value); },
          }),
        ]);
      }
      return h("div", { className: "js-drafts" }, [
        h("p", { className: "js-muted", key: "hint" },
          "Ablauf: Entwurf aus einer Stelle anlegen (Lebenslauf, ggf. Anschreiben, E-Mail-Text), prüfen und anpassen, " +
          "freigeben, dann senden. Änderungen setzen die Freigabe zurück. Anhänge: Lebenslauf-PDF" +
          (autoSend ? " und Anschreiben-PDF, sofern vorhanden." : " (und Anschreiben-PDF, wenn die Anzeige eines verlangt).")),
        h("div", { className: "js-draft-settings", key: "settings" }, [
          h("label", { className: "js-check", key: "auto", title: "Nur wirksam, wenn der Versand eingerichtet ist (SMTP; bei Outlook zusätzlich Microsoft-OAuth)." }, [
            h("input", {
              type: "checkbox", key: "i", checked: autoSend, disabled: draftBusy,
              onChange: function (e) { toggleAutoSend(e.target.checked); },
            }),
            h("span", { key: "s" }, "Nach Freigabe automatisch senden"),
          ]),
          h("span", { className: "js-muted", key: "smtp" },
            oauthOk
              ? "Microsoft-OAuth verbunden" + (oauthInfo.account ? " als " + oauthInfo.account : "") + " – Versand per XOAUTH2."
              : smtpOk ? "SMTP eingerichtet (Passwort)."
                : (info.smtp && info.smtp.detail) || "SMTP nicht eingerichtet."),
        ]),
        oauthInfo ? h("details", {
          className: "js-oauth", key: "oauth-form",
          open: !oauthOk && /outlook|hotmail|live\.com/i.test(String((smtpInfo && smtpInfo.host) || "")),
        }, [
          h("summary", { key: "sum" },
            "Microsoft-OAuth (Entra-App)" + (oauthOk ? " · verbunden ✓" :
              oauthInfo.configured ? " · nicht angemeldet" : " · nicht eingerichtet")),
          h("p", { className: "js-muted", key: "hint" },
            "Für Outlook.com/Hotmail (privater Account): Entra-App in einem eigenen Mandanten registrieren " +
            "(ein privater Microsoft-Account allein hat meist keinen Mandanten für App-Registrierungen; ein " +
            "kostenloses Azure-Konto legt einen an). Supported account types: persönliche Microsoft-Konten " +
            "(oder Mandant + persönliche Konten), Authentication → „Allow public client flows“ = Ja, " +
            "API permissions → Office 365 Exchange Online → Delegated → SMTP.Send. Client-ID eintragen und " +
            "„Mit Microsoft anmelden“; Code im Browser bestätigen. " +
            "Tokens liegen nur lokal in ~/.hermes/job-search/oauth.json (Rechte 600)."),
          h("div", { className: "js-smtp-grid", key: "grid" }, [
            oauthField("client_id", "Entra-App Client-ID", "text", "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"),
            oauthField("tenant", "Tenant", "text", "consumers (privat) / common / Tenant-ID"),
          ]),
          oauthOk ? h("p", { className: "js-muted", key: "who" },
            "Angemeldet als " + (oauthInfo.account || "Microsoft-Konto") +
            ". Die SMTP-Anmeldung nutzt XOAUTH2; das gespeicherte SMTP-Passwort wird ignoriert.") : null,
          oauthPending ? h("div", { className: "js-oauth-pending", key: "pending" }, [
            h("p", { key: "p" }, ["Öffne ", h("a", {
              key: "l", className: "js-link", href: oauthPending.verification_uri,
              target: "_blank", rel: "noopener noreferrer",
            }, oauthPending.verification_uri), " und gib diesen Code ein:"]),
            h("div", { key: "c", className: "js-oauth-code" }, oauthPending.user_code || ""),
            h("p", { key: "w", className: "js-muted" }, "Warte auf Bestätigung im Browser …"),
          ]) : null,
          h("div", { className: "js-profile-actions", key: "actions" }, [
            h("button", {
              className: "js-btn", key: "save", disabled: oauthBusy || !!oauthPending,
              onClick: function () { saveOauth(); },
            }, "Client-ID speichern"),
            h("button", {
              className: "js-btn js-btn-primary", key: "login",
              disabled: oauthBusy || !!oauthPending || !String(of.client_id || "").trim(),
              title: "Startet den Microsoft-Gerätecode-Flow; der Code wird im Browser bestätigt.",
              onClick: function () { startOauth(); },
            }, oauthOk ? "Erneut anmelden" : "Mit Microsoft anmelden"),
            oauthPending ? h("button", {
              className: "js-btn", key: "cancel", disabled: oauthBusy,
              onClick: cancelOauth,
            }, "Abbrechen") : null,
            oauthOk ? h("button", {
              className: "js-btn", key: "out", disabled: oauthBusy,
              onClick: function () { disconnectOauth(); },
            }, "Abmelden") : null,
          ]),
          oauthMsg ? h("p", { className: "js-muted", key: "msg" }, oauthMsg) : null,
        ]) : null,
        smtpInfo ? h("details", { className: "js-smtp", key: "smtp-form", open: !smtpOk }, [
          h("summary", { key: "sum" },
            "E-Mail-Konto für den Versand" + (smtpOk ? " · eingerichtet ✓" : " · nicht eingerichtet")),
          h("p", { className: "js-muted", key: "hint" },
            "Zugangsdaten liegen nur lokal in ~/.hermes/job-search/smtp.json (Rechte 600); " +
            "das Passwort wird nie zurückgezeigt. Gmail: App-Passwort verwenden, nicht das Kontopasswort. " +
            "Outlook.com/Hotmail lehnt Passwort-Login ab (535 5.7.139, Basic Auth deaktiviert): dort oben " +
            "Microsoft-OAuth verbinden – teste danach hier „Verbindung testen“ (nutzt dann XOAUTH2)."),
          h("div", { className: "js-smtp-grid", key: "grid" }, [
            smtpField("host", "SMTP-Host", "text", "z. B. smtp.gmail.com"),
            smtpField("port", "Port", "number", "587"),
            smtpField("username", "Benutzername", "text", "meist die E-Mail-Adresse"),
            smtpField("password", "Passwort" + (smtpInfo.password_set ? " · gesetzt ✓" : ""),
              "password", smtpInfo.password_set ? "leer lassen zum Behalten" : ""),
            smtpField("from_addr", "Absenderadresse", "email", "name@domain.de"),
          ]),
          h("div", { className: "js-profile-actions", key: "checks" }, [
            h("label", { className: "js-check", key: "tls" }, [
              h("input", {
                type: "checkbox", key: "i", checked: !!sf.starttls, disabled: smtpBusy,
                onChange: function (e) { editSmtp("starttls", e.target.checked); },
              }),
              h("span", { key: "s" }, "STARTTLS (meist Port 587)"),
            ]),
            h("label", { className: "js-check", key: "ssl" }, [
              h("input", {
                type: "checkbox", key: "i", checked: !!sf.ssl, disabled: smtpBusy,
                onChange: function (e) { editSmtp("ssl", e.target.checked); },
              }),
              h("span", { key: "s" }, "SSL (Port 465)"),
            ]),
          ]),
          h("div", { className: "js-profile-actions", key: "actions" }, [
            h("button", {
              className: "js-btn", key: "save", disabled: smtpBusy,
              onClick: function () { saveSmtp(); },
            }, "E-Mail-Konto speichern"),
            h("button", {
              className: "js-btn", key: "test", disabled: smtpBusy || !smtpOk,
              title: smtpOk ? "Verbindet sich und meldet sich an (mit Microsoft-OAuth per XOAUTH2), ohne eine E-Mail zu senden." : "Erst speichern.",
              onClick: function () { testSmtp(); },
            }, "Verbindung testen"),
          ]),
          smtpMsg ? h("p", { className: "js-muted", key: "msg" }, smtpMsg) : null,
        ]) : null,
        candidates.length ? h("div", { className: "js-candidates", key: "cand" }, [
          h("div", { className: "js-muted", key: "t" }, "Kandidaten ohne Entwurf (Score ≥ 3):"),
          h("div", { className: "js-profile-actions", key: "list" }, candidates.map(function (c) {
            return h("button", {
              key: c.id, className: "js-btn", disabled: draftBusy,
              onClick: function () { createDraftFromJob(c); },
              title: c.location || "",
            }, "＋ " + (c.title || "(ohne Titel)") + " · " + (c.company || "") +
              (c.score != null ? " (" + Number(c.score).toFixed(1) + ")" : ""));
          })),
        ]) : null,
        !list.length ? h("p", { className: "js-muted", key: "empty" },
          "Noch keine Entwürfe. Stelle im Tab „Stellen“ aufklappen und „Bewerbungsentwurf anlegen“ klicken.") : null,
        h("div", { className: "js-list", key: "list" }, list.map(function (d) {
          const e = draftEdits[d.id] || {};
          const toVal = e.to_addr !== undefined ? e.to_addr : (d.to_addr || "");
          const subjVal = e.subject !== undefined ? e.subject : (d.subject || "");
          const bodyVal = e.body !== undefined ? e.body : (d.body || "");
          const dirty = Object.keys(e).length > 0;
          const frozen = d.status === "sent";
          const isOpen = !!openDrafts[d.id];
          const children = [
            h("div", { className: "js-draft-head", key: "head" }, [
              h(ScoreBadge, { key: "sc", score: d.score }),
              h("div", { className: "js-job-main", key: "main" }, [
                h("div", { className: "js-job-title", key: "t" }, d.title || "(ohne Titel)"),
                h("div", { className: "js-job-meta", key: "m" },
                  [d.company, d.location, d.source, "Sprache " + (d.language || "de"),
                   d.cover_letter ? "mit Anschreiben" : "ohne Anschreiben"].filter(Boolean).join(" · ")),
              ]),
              h("span", { className: "js-draft-badge js-draft-badge-" + d.status, key: "st" },
                DRAFT_STATUS_LABEL[d.status] || d.status),
              h("button", {
                className: "js-btn js-draft-toggle", key: "toggle",
                "aria-expanded": isOpen ? "true" : "false",
                title: isOpen ? "Entwurf zuklappen" : "Entwurf aufklappen",
                onClick: function () { toggleDraft(d.id); },
              }, isOpen ? "Schließen ▾" : "Öffnen ▸"),
            ]),
          ];
          if (isOpen) {
            children.push(
              h("div", { className: "js-draft-docs", key: "docs" }, [
                h("button", {
                  className: "js-btn js-btn-link", key: "r", disabled: !(d.files && d.files.resume_pdf),
                  onClick: function () { openDraftFile(d, "resume.pdf"); },
                }, "Lebenslauf.pdf öffnen"),
                h("button", {
                  className: "js-btn js-btn-link", key: "c", disabled: !(d.files && d.files.cover_letter_pdf),
                  onClick: function () { openDraftFile(d, "cover_letter.pdf"); },
                }, "Anschreiben.pdf öffnen"),
                d.url ? h("a", {
                  className: "js-link", key: "orig", href: d.url, target: "_blank", rel: "noreferrer",
                }, "Anzeige öffnen ↗") : null,
                d.sent_at ? h("span", { className: "js-muted", key: "sent" }, "Gesendet: " + d.sent_at) : null,
                d.approved_at && d.status === "approved"
                  ? h("span", { className: "js-muted", key: "appr" }, "Freigegeben: " + d.approved_at) : null,
              ]),
              h("label", { className: "js-field", key: "to" }, [
                h("span", { key: "l" }, "An (E-Mail)"),
                h("input", {
                  key: "i", className: "js-input", type: "email", value: toVal, disabled: frozen || draftBusy,
                  placeholder: "keine Adresse in der Anzeige gefunden – bitte eintragen",
                  onChange: function (ev) { editDraft(d.id, "to_addr", ev.target.value); },
                }),
              ]),
              h("label", { className: "js-field", key: "subj" }, [
                h("span", { key: "l" }, "Betreff"),
                h("input", {
                  key: "i", className: "js-input", value: subjVal, disabled: frozen || draftBusy,
                  onChange: function (ev) { editDraft(d.id, "subject", ev.target.value); },
                }),
              ]),
              h("label", { className: "js-field", key: "body" }, [
                h("span", { key: "l" }, "E-Mail-Text"),
                h("textarea", {
                  key: "i", className: "js-textarea js-draft-body", value: bodyVal, rows: 10,
                  spellCheck: false, disabled: frozen || draftBusy,
                  onChange: function (ev) { editDraft(d.id, "body", ev.target.value); },
                }),
              ]),
            );
            if (d.error || d.send_error) {
              children.push(h("div", { className: "js-error", key: "err" },
                d.send_error || d.error));
            }
            children.push(
              h("div", { className: "js-profile-actions", key: "actions" }, [
                !frozen ? h("button", {
                  key: "save", className: "js-btn", disabled: draftBusy || !dirty,
                  onClick: function () { saveDraft(d); },
                }, "Speichern") : null,
                !frozen ? h("button", {
                  key: "regen", className: "js-btn", disabled: draftBusy,
                  onClick: function () { regenerateDraft(d); },
                }, "Neu erzeugen") : null,
                !frozen && d.status !== "approved" ? h("button", {
                  key: "approve", className: "js-btn js-btn-primary", disabled: draftBusy || dirty,
                  title: dirty ? "Erst speichern – Freigabe gilt für den gespeicherten Stand." : "",
                  onClick: function () { approveDraft(d); },
                }, autoSend ? "Freigeben & senden" : "Freigeben") : null,
                d.status === "approved" ? h("button", {
                  key: "send", className: "js-btn js-btn-primary", disabled: draftBusy || dirty,
                  title: dirty ? "Erst speichern – Senden nutzt den gespeicherten Stand." : (smtpOk ? "" : "SMTP nicht eingerichtet"),
                  onClick: function () { sendDraft(d); },
                }, "Jetzt senden") : null,
                d.status === "sent" ? h("span", { className: "js-muted", key: "done" },
                  "Versendet – Entwurf gesperrt.") : null,
              ]),
            );
          }
          return h("div", {
            className: "js-draft js-draft-" + d.status + (isOpen ? " js-draft-open" : " js-draft-closed"),
            key: d.id,
          }, children);
        })),
      ]);
    }

    function renderApplications() {
      const apps = overview ? overview.applications : [];
      if (!apps.length) return h("p", { className: "js-muted" }, "Noch keine Bewerbung getrackt.");
      return h("table", { className: "js-table" }, [
        h("thead", { key: "head" }, h("tr", {}, [
          h("th", { key: "j" }, "Stelle"), h("th", { key: "c" }, "Firma"),
          h("th", { key: "s" }, "Status"), h("th", { key: "f" }, "Follow-up"),
        ])),
        h("tbody", { key: "body" }, apps.map(function (app) {
          return h("tr", { key: app.id }, [
            h("td", { key: "t" }, app.title || ""),
            h("td", { key: "c" }, app.company || ""),
            h("td", { key: "s" }, h("select", {
              className: "js-select",
              value: app.status,
              disabled: busy,
              onChange: function (e) { updateApp(app, e.target.value, app.notes); },
            }, STATUSES.map(function (s) {
              return h("option", { value: s, key: s }, STATUS_LABEL[s]);
            }))),
            h("td", { key: "f" }, app.next_followup_at || "–"),
          ]);
        })),
      ]);
    }

    function renderFollowups() {
      const items = overview ? overview.followups : [];
      if (!items.length) return h("p", { className: "js-muted" }, "Keine fälligen Follow-ups.");
      return h("div", { className: "js-list" }, items.map(function (item) {
        return h("div", { className: "js-followup", key: item.id }, [
          h("strong", { key: "d" }, item.next_followup_at),
          h("span", { key: "t" }, " · " + (item.company || "") + " — " + (item.title || "")),
          h("span", { className: "js-status js-status-" + item.status, key: "s" },
            " " + (STATUS_LABEL[item.status] || item.status)),
        ]);
      }));
    }

    function renderScanPanel() {
      const src = overview ? overview.sources : null;
      if (!src) return null;
      const items = Object.keys(SRC_LABEL).filter(function (k) { return src[k] !== undefined; })
        .map(function (k) {
          const v = src[k];
          if (Array.isArray(v)) {
            return [k, SRC_LABEL[k], v.length ? v.join(", ") : "–", v.length > 0, false, null];
          }
          return [k, SRC_LABEL[k], v.enabled ? "aktiv" : "aus", !!v.enabled, true, !!v.enabled];
        });
      return h("div", { className: "js-scan" }, [
        h("p", { className: "js-muted", key: "hint" },
          "Aggregatoren und Bundesagentur schaltest du hier ein/aus; Firmen-Boards über ihre Slug-Liste in config.json (leer = aus)."),
        h("table", { className: "js-table", key: "t" }, h("tbody", {}, items.map(function (row) {
          return h("tr", { key: row[0] }, [
            h("td", { key: "n" }, row[1]),
            h("td", { key: "v" }, row[2]),
            h("td", { key: "a" }, [
              row[4] ? h("button", {
                key: "t", className: "js-btn", disabled: busy,
                onClick: function () { toggleSource(row[0], !row[5]); },
              }, row[5] ? "ausschalten" : "einschalten") : null,
              h("button", {
                key: "s", className: "js-btn", disabled: busy || !row[3],
                onClick: function () { scan(row[0]); },
              }, "scannen"),
            ]),
          ]);
        }))),
        h("div", { className: "js-creds", key: "creds" }, [
          h("p", { className: "js-muted", key: "h" },
            "API-Schlüssel der optionalen Quellen – lokal in ~/.hermes/job-search/config.json (Rechte 600), " +
            "gespeicherte Werte werden nie angezeigt. Eintragen, dann Quelle in der Tabelle oben einschalten und scannen."),
          creds ? [
            ["adzuna", [["app_id", "Adzuna App-ID", false], ["app_key", "Adzuna App-Key", true]]],
            ["jsearch", [["api_key", "JSearch API-Key", true]]],
          ].map(function (spec) {
            const name = spec[0];
            const cur = creds[name] || {};
            const inputs = keyInputs[name] || {};
            return h("div", { className: "js-cred", key: name }, [
              h("strong", { key: "n" }, SRC_LABEL[name] || name),
              ...spec[1].map(function (f) {
                const field = f[0];
                const set = !!cur[field];
                return h("label", { className: "js-field", key: field }, [
                  h("span", { key: "l" }, f[1] + (set ? " · gesetzt ✓" : " · fehlt")),
                  h("input", {
                    key: "i", className: "js-input",
                    type: f[2] ? "password" : "text",
                    autoComplete: "off", spellCheck: false,
                    value: inputs[field] || "",
                    placeholder: set ? "neu eingeben zum Ersetzen" : "",
                    disabled: busy,
                    onChange: function (ev) { editKey(name, field, ev.target.value); },
                  }),
                ]);
              }),
              name === "jsearch" ? h("label", { className: "js-field", key: "host" }, [
                h("span", { key: "l" }, "JSearch-Anbieter"),
                h("select", {
                  key: "s", className: "js-select",
                  value: inputs.host || cur.host || "openwebninja",
                  disabled: busy,
                  onChange: function (ev) { editKey(name, "host", ev.target.value); },
                }, [
                  h("option", { value: "openwebninja", key: "o" }, "openwebninja.com"),
                  h("option", { value: "rapidapi", key: "r" }, "RapidAPI (rapidapi.com)"),
                ]),
              ]) : null,
              h("div", { className: "js-creds-actions", key: "a" }, [
                h("button", {
                  key: "s", className: "js-btn", disabled: busy,
                  onClick: function () { saveKeys(name); },
                }, "Schlüssel speichern"),
                h("span", { className: "js-muted", key: "e" },
                  cur.enabled ? "Quelle aktiv" : "Quelle aus – in der Tabelle einschalten"),
              ]),
            ]);
          }) : h("p", { className: "js-muted", key: "loading" }, "lade Schlüsselstatus …"),
        ]),
        overview.stats.last_scan ? h("p", { className: "js-muted", key: "last" },
          "Letzter Scan: " + (overview.stats.last_scan.finished_at || "") +
          " · " + overview.stats.last_scan.new + " neu") : null,
      ]);
    }

    const tabs = [
      ["jobs", "Stellen"], ["drafts", "Entwürfe"], ["applications", "Bewerbungen"],
      ["followups", "Follow-ups"], ["scan", "Scan"], ["profile", "Profil"],
    ];

    return h("main", { id: "hermes-job-search" }, [
      h("header", { className: "js-header", key: "header" }, [
        h("div", { key: "t" }, [
          h("h1", { className: "js-title", key: "h" }, "Job Search"),
          h("div", { className: "js-subtitle", key: "s" },
            overview && overview.profile.present
              ? "Profil: " + (overview.profile.name || "ohne Namen") + " · lokal unter " + overview.home
              : "Kein Profil gefunden unter " + (overview ? overview.profile.path : "~/.hermes/job-search/profile.md")),
        ]),
        h("button", {
          className: "js-btn js-btn-primary", key: "scan", disabled: busy,
          onClick: function () { scan(null); },
        }, busy ? "läuft …" : "Alles scannen"),
      ]),
      error ? h("div", { className: "js-error", key: "err" }, error) : null,
      flash ? h("div", { className: "js-flash", key: "flash" }, flash) : null,
      overview && !overview.profile.present
        ? h("p", { className: "js-callout", key: "noprofile" },
          "Kein Profil — im Tab „Profil“ ausfüllen oder Lebenslauf hochladen.")
        : null,
      renderStats(),
      h("nav", { className: "js-tabs", key: "tabs" }, tabs.map(function (t) {
        return h("button", {
          key: t[0], className: "js-tab" + (tab === t[0] ? " js-tab-active" : ""),
          onClick: function () { setTab(t[0]); },
        }, t[1] + (t[0] === "followups" && overview && overview.stats.due_followups
          ? " (" + overview.stats.due_followups + ")" : ""));
      })),
      tab === "jobs" ? h("div", { className: "js-filter", key: "filter" }, [
        [[ "all", "Alle"], ["apply", "≥ 4"], ["consider", "≥ 3"], ["unscored", "unbewertet"]].map(function (f) {
          return h("button", {
            key: f[0], className: "js-pill" + (filter === f[0] ? " js-pill-active" : ""),
            onClick: function () { setFilter(f[0]); },
          }, f[1]);
        }),
        h("span", { className: "js-search", key: "search" }, [
          h("input", {
            key: "i", className: "js-input js-search-input", type: "search",
            placeholder: "Suchen: Firma, Titel, Ort, Text …",
            value: searchText,
            onChange: function (ev) { setSearchText(ev.target.value); },
          }),
          searchText ? h("button", {
            key: "x", className: "js-btn js-btn-link", title: "Suche leeren",
            onClick: function () { setSearchText(""); },
          }, "×") : null,
          h("span", { className: "js-muted", key: "c" },
            query ? jobs.length + " Treffer" : jobs.length + " Stellen"),
        ]),
        h("label", {
          className: "js-check", key: "agencies",
          title: "Postings von Personalüberlassung, Vermittlungsagenturen und Recruitern ausblenden – auch bei künftigen Scans.",
        }, [
          h("input", {
            type: "checkbox", key: "i", checked: excludeAgencies, disabled: busy,
            onChange: function (e) { toggleAgencies(e.target.checked); },
          }),
          h("span", { key: "s" }, "Ohne Vermittler/Zeitarbeit"),
        ]),
      ]) : null,
      tab === "jobs" ? renderJobs()
        : tab === "drafts" ? renderDrafts()
        : tab === "applications" ? renderApplications()
          : tab === "followups" ? renderFollowups()
            : tab === "scan" ? renderScanPanel() : renderProfile(),
    ]);
  }

  registry.register("hermes-job-search", JobSearchApp);
})();
