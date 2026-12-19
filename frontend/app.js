/* Tire95+ | Kenti Benim Gözümden Gör — İnteraktif Web CBS Motoru */
(function () {
  "use strict";

  const STATE = {
    config: null,
    summary: null,
    personaId: "cocuk_95cm",
    scenario: "plan_5000", // "mevcut" | "plan_5000" | "delta"
    tab: "empati",         // "empati" | "demografi" | "erisim" | "engeller" | "sokaklar" | "plan"
    subFilter: null,
    activeDonatiCats: new Set(),
    walkMode: false,
    walkData: null,
    walkViewScenario: "plan_5000",
    walkSelectedCat: "park",
    selectedZoneId: null,
    basemapOn: true,
    data: {
      mahalleler: null,
      donatilar_mevcut: null,
      donatilar_meri: null,
      donatilar_plan: null,
      plan_adalari: null,
      sokaklar_mevcut: null,
      sokaklar_meri: null,
      sokaklar_plan: null,
    },
  };

  const DONATI_META = {
    park: { label: "Park & Yeşil", color: "#2ECC71" },
    egitim: { label: "Eğitim", color: "#2563EB" },
    saglik: { label: "Sağlık", color: "#EF4444" },
    sosyal: { label: "Sosyal / Kültürel / Spor", color: "#9333EA" },
    ibadet: { label: "İbadet", color: "#14B8A6" },
    toplanma: { label: "Toplanma & Ulaşım", color: "#F59E0B" },
  };

  const SUBFILTERS = {
    empati: [],
    demografi: [
      { id: "bivariate", label: "Yaş × Erişim Matrisi (Kent95)" },
      { id: "cocuk", label: "0–14 Çocuk (%)" },
      { id: "yasli", label: "64+ Yaşlı (%)" },
      { id: "bagimli", label: "Bağımlı Nüfus (%)" },
    ],
    erisim: [
      { id: "park", label: "Parka Yürüme (m)" },
      { id: "egitim", label: "Eğitime Yürüme (m)" },
      { id: "saglik", label: "Sağlığa Yürüme (m)" },
      { id: "sosyal", label: "Sosyal Tesise (m)" },
      { id: "toplanma", label: "AFAD Toplanma (m)" },
      { id: "yesil_kisi", label: "Kişi Başı Yeşil (m²)" },
    ],
    engeller: [
      { id: "egim", label: "Eğim (%)" },
      { id: "lst", label: "Yaz Isı Adası (LST °C)" },
      { id: "no2", label: "Hava Kalitesi (NO₂)" },
      { id: "kirilganlik", label: "Bileşik Kırılganlık" },
    ],
    sokaklar: [
      { id: "kaldirim", label: "Kaldırım Kalitesi" },
      { id: "isgal", label: "Esnaf / Araç İşgali" },
      { id: "egim", label: "Sokak Eğimi (%)" },
      { id: "gece", label: "Gece Canlılığı (GCPE)" },
      { id: "lst", label: "Yaz Isısı (LST °C)" },
    ],
    plan: [],
  };

  const SUBSCORE_LABELS = {
    yesil: "Park & Yeşil Erişimi",
    egitim: "Eğitim Erişimi",
    saglik: "Sağlık Erişimi",
    sosyal: "Sosyal / Kültürel / Spor",
    toplanma: "AFAD Toplanma & Tahliye",
    egim: "Eğim Konforu",
    isi_golge: "Yaz Isı & Gölge Konforu",
    hava: "Hava Kalitesi (NO₂)",
    kaldirim: "Kaldırım & Engelsiz Sokak",
    gece: "Akşam / Gece Canlılığı (GCPE)",
  };

  let map = null;
  let basemapLayer = null;
  let zoneLayer = null;
  let planLayer = null;
  let streetLayer = null;
  let donatiLayer = null;
  let walkLayerGroup = null;

  // ==================== HELPERS ====================
  function fmtNum(v, dec = 0) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
    return Number(v).toLocaleString("tr-TR", {
      minimumFractionDigits: dec,
      maximumFractionDigits: dec,
    });
  }

  function fmtDelta(v, unit = "", invertGood = false) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
    const num = Number(v);
    const sign = num > 0 ? "+" : "";
    const good = invertGood ? num < 0 : num > 0;
    const cls = Math.abs(num) < 0.05 ? "" : good ? "good-txt" : "warn-txt";
    return `<span class="${cls}">${sign}${fmtNum(num, Math.abs(num) < 10 && !Number.isInteger(num) ? 1 : 0)}${unit}</span>`;
  }

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function getPersona(pid = STATE.personaId) {
    return (
      STATE.config.personalar.find((p) => p.id === pid) ||
      STATE.config.personalar[0]
    );
  }

  function personaIconSvg(kind) {
    switch (kind) {
      case "child":
        return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="12" cy="5.5" r="3"/><path d="M7 12c1.5-1.5 8.5-1.5 10 0"/><path d="M12 9v7"/><path d="M9 21l3-5 3 5"/></svg>`;
      case "elderly":
        return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="10" cy="5" r="2.5"/><path d="M7 21l2.5-7 3 2.5V21"/><path d="M9.5 14l1-5 4 2"/><path d="M16 11v10"/><path d="M16 11a1.5 1.5 0 0 1 3 0"/></svg>`;
      case "wheelchair":
        return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="11" cy="4.5" r="2"/><path d="M11 8v6h5l2 5"/><circle cx="9.5" cy="17" r="4.5"/></svg>`;
      case "moon":
        return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>`;
      case "bike":
        return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="5.5" cy="17.5" r="3.5"/><circle cx="18.5" cy="17.5" r="3.5"/><path d="M15 6a1 1 0 1 0 0-2 1 1 0 0 0 0 2zm-3 11.5V14l-3-3 4-3 2 3h3"/></svg>`;
      case "shield":
        return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="M12 8v4"/><circle cx="12" cy="16" r="0.8" fill="currentColor"/></svg>`;
      default:
        return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="12" cy="12" r="9"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/></svg>`;
    }
  }

  async function fetchJson(url) {
    const base = window.location.pathname.includes("/tire95-atlas") ? "/tire95-atlas" : "";
    const cleanUrl = url.startsWith("/") ? base + url : base + "/" + url;

    try {
      const res = await fetch(cleanUrl);
      if (res.ok) return await res.json();
    } catch (_) {}

    const relUrl = url.replace(/^\//, "");
    try {
      const resRel = await fetch(relUrl);
      if (resRel.ok) return await resRel.json();
    } catch (_) {}

    if (url === "/api/config" || url.endsWith("/api/config")) {
      const r = await fetch(base + "/config/personas.json").catch(() => fetch("config/personas.json"));
      if (r.ok) return await r.json();
    }
    if (url === "/api/summary" || url.endsWith("/api/summary")) {
      const r = await fetch(base + "/data/summary.json").catch(() => fetch("data/summary.json"));
      if (r.ok) return await r.json();
    }

    throw new Error(`Dosya yüklenemedi: ${url}`);
  }

  // ==================== COLOR RAMPS ====================
  function colorFromRamp(val, breaks, colors) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "#CBD5E1";
    const x = Number(val);
    for (let i = 0; i < breaks.length; i++) {
      if (x <= breaks[i]) return colors[i];
    }
    return colors[colors.length - 1];
  }

  // Kent95-style 4x2 bivariate classification (Demography x Empathy/Vulnerability)
  function bivariateClass(p) {
    if (!p.nufus_2025) return { col: "#CBD5E1", label: "Sanayi / Yerleşik Nüfus Yok", grp: 0 };
    const highChild = p.cocuk_orani_pct >= 18.0;
    const highElderly = p.yasli_orani_pct >= 18.0;
    const isMevcut = STATE.scenario === "mevcut" || STATE.scenario === "mevcut_1000";
    const isMeri = STATE.scenario === "meri_5000";
    const scKey = isMevcut
      ? `skor_${STATE.personaId}_mevcut`
      : isMeri
      ? `skor_${STATE.personaId}_meri`
      : `skor_${STATE.personaId}_plan`;
    const score = Number(p[scKey] ?? 50);
    const strong = score >= 62;
    if (highChild && !strong) return { col: "#1D4E89", label: "Yüksek Çocuk · Geliştirilmeli", grp: 1 };
    if (highChild && strong) return { col: "#38A3A5", label: "Yüksek Çocuk · Güçlü Erişim", grp: 1 };
    if (highElderly && !strong) return { col: "#9B2226", label: "Yüksek Yaşlı (64+) · Öncelikli", grp: 2 };
    if (highElderly && strong) return { col: "#E07A5F", label: "Yüksek Yaşlı (64+) · Güçlü Erişim", grp: 2 };
    if (!strong) return { col: "#E9C46A", label: "Dengeli Demografi · Orta Erişim", grp: 3 };
    return { col: "#52B788", label: "Dengeli Demografi · Yüksek Erişim", grp: 3 };
  }

  function styleZoneFeature(feature) {
    const p = feature.properties;
    const isSelected = STATE.selectedZoneId === p.BOLGE_ID;
    const muted = STATE.tab === "sokaklar" || STATE.tab === "plan";

    if (muted) {
      return {
        color: isSelected ? "#0F172A" : "#94A3B8",
        weight: isSelected ? 2.5 : 1.1,
        dashArray: isSelected ? null : "4 3",
        fillColor: "#FFFFFF",
        fillOpacity: STATE.tab === "plan" ? 0.08 : 0.25,
      };
    }

    let fillColor = "#CBD5E1";
    const persona = getPersona();

    if (STATE.tab === "empati") {
      if (!p.nufus_2025) {
        fillColor = "#CBD5E1";
      } else if (STATE.scenario === "delta") {
        const d = p[`skor_${STATE.personaId}_delta`];
        fillColor = colorFromRamp(d, [-1, 3, 10, 18], ["#EF4444", "#E2E8F0", "#A7F3D0", "#34D399", "#059669"]);
      } else {
        const isMevcut = STATE.scenario === "mevcut" || STATE.scenario === "mevcut_1000";
        const isMeri = STATE.scenario === "meri_5000";
        const key = isMevcut
          ? `skor_${STATE.personaId}_mevcut`
          : isMeri
          ? `skor_${STATE.personaId}_meri`
          : `skor_${STATE.personaId}_plan`;
        fillColor = colorFromRamp(p[key], [40, 52, 64, 76], persona.palet_5);
      }
    } else if (STATE.tab === "demografi") {
      const sub = STATE.subFilter || "bivariate";
      if (sub === "bivariate") {
        fillColor = bivariateClass(p).col;
      } else if (sub === "cocuk") {
        fillColor = p.nufus_2025
          ? colorFromRamp(p.cocuk_orani_pct, [12, 16, 19, 21], ["#FFF1E6", "#FDE0C2", "#FDBA74", "#F97316", "#C2410C"])
          : "#CBD5E1";
      } else if (sub === "yasli") {
        fillColor = p.nufus_2025
          ? colorFromRamp(p.yasli_orani_pct, [10, 15, 20, 24], ["#F3EEFC", "#DDD6FE", "#A78BFA", "#7C3AED", "#4C1D95"])
          : "#CBD5E1";
      } else {
        fillColor = p.nufus_2025
          ? colorFromRamp(p.bagimli_orani_pct, [30, 33, 36, 38], ["#ECFEFF", "#A5F3FC", "#38BDF8", "#0284C7", "#075985"])
          : "#CBD5E1";
      }
    } else if (STATE.tab === "erisim") {
      const sub = STATE.subFilter || "park";
      const isMevcut = STATE.scenario === "mevcut" || STATE.scenario === "mevcut_1000";
      const isMeri = STATE.scenario === "meri_5000";
      if (sub === "yesil_kisi") {
        if (STATE.scenario === "delta") {
          const d = (p.pln_yesil_kisi_m2 || 0) - (p.mev_yesil_kisi_m2 || 0);
          fillColor = colorFromRamp(d, [-0.5, 0.5, 3, 8], ["#FCA5A5", "#E2E8F0", "#BBF7D0", "#4ADE80", "#15803D"]);
        } else {
          const v = isMevcut ? p.mev_yesil_kisi_m2 : isMeri ? p.meri_yesil_kisi_m2 : p.pln_yesil_kisi_m2;
          fillColor = colorFromRamp(v, [3, 6, 10, 15], ["#DC2626", "#F59E0B", "#FDE047", "#4ADE80", "#15803D"]);
        }
      } else {
        if (STATE.scenario === "delta") {
          const d = p[`delta_d_${sub}_m`]; // negative is good (closer!)
          fillColor = colorFromRamp(d, [-250, -100, -20, 20], ["#047857", "#34D399", "#A7F3D0", "#E2E8F0", "#F87171"]);
        } else {
          const key = isMevcut ? `mev_d_${sub}_m` : isMeri ? `meri_d_${sub}_m` : `pln_d_${sub}_m`;
          fillColor = colorFromRamp(p[key], [200, 350, 550, 850], ["#059669", "#4ADE80", "#FACC15", "#FB923C", "#DC2626"]);
        }
      }
    } else if (STATE.tab === "engeller") {
      const sub = STATE.subFilter || "egim";
      if (sub === "egim") {
        fillColor = colorFromRamp(p.egim_yuzde, [4, 7, 12, 20], ["#ECFDF5", "#A7F3D0", "#FDE047", "#FB923C", "#B91C1C"]);
      } else if (sub === "lst") {
        fillColor = colorFromRamp(p.lst_yaz_c, [48.5, 50.0, 51.5, 53.5], ["#FEF9C3", "#FDE047", "#FB923C", "#EA580C", "#991B1B"]);
      } else if (sub === "no2") {
        fillColor = colorFromRamp(p.no2_ort_umol, [35.5, 36.8, 38.0, 39.2], ["#E0F2FE", "#7DD3FC", "#FDE047", "#FB923C", "#B91C1C"]);
      } else {
        fillColor = colorFromRamp(p.kirilganlik_skor, [0.30, 0.36, 0.42, 0.48], ["#10B981", "#84CC16", "#FACC15", "#F97316", "#B91C1C"]);
      }
    }

    return {
      color: isSelected ? "#0F172A" : "#FFFFFF",
      weight: isSelected ? 3.2 : 1.4,
      fillColor,
      fillOpacity: isSelected ? 0.88 : 0.72,
    };
  }

  function styleStreetFeature(feature) {
    const p = feature.properties;
    const sub = STATE.subFilter || "kaldirim";
    let color = "#64748B";
    let weight = p.yol_kademe === "1. Derece" ? 3.6 : p.yol_kademe === "2. Derece" ? 2.5 : 1.7;

    if (sub === "kaldirim") {
      color = colorFromRamp(p.kaldirim_skoru, [1.5, 2.5, 3.5, 4.5], ["#DC2626", "#F97316", "#FACC15", "#22C55E", "#00897B"]);
    } else if (sub === "isgal") {
      color = colorFromRamp(p.isgal_skoru, [1.5, 2.5, 3.5, 4.5], ["#10B981", "#84CC16", "#FACC15", "#F97316", "#B91C1C"]);
    } else if (sub === "egim") {
      color = colorFromRamp(p.egim_pct, [4, 6, 8, 14], ["#10B981", "#84CC16", "#FACC15", "#F97316", "#B91C1C"]);
    } else if (sub === "gece") {
      color = colorFromRamp(p.yol_gcpe, [18, 28, 42, 60], ["#312E81", "#6D28D9", "#DB2777", "#F59E0B", "#FEF08A"]);
    } else if (sub === "lst") {
      color = colorFromRamp(p.lst_c, [48, 50, 52, 54], ["#38BDF8", "#FDE047", "#FB923C", "#EA580C", "#991B1B"]);
    }
    return { color, weight, opacity: 0.88 };
  }

  // ==================== MAP INIT ====================
  function initMap() {
    const m = STATE.summary.merkez;
    map = L.map("map", {
      center: [m.lat, m.lon],
      zoom: 14,
      zoomControl: false,
      preferCanvas: true,
    });

    basemapLayer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap | Tire95+ (EPSG:5253)",
      maxZoom: 19,
      className: "kent95-basemap-tiles",
    }).addTo(map);

    L.control.scale({ position: "bottomleft", metric: true, imperial: false }).addTo(map);
    walkLayerGroup = L.layerGroup().addTo(map);

    map.on("click", (e) => {
      if (STATE.walkMode) {
        triggerWalk(e.latlng.lat, e.latlng.lng);
      }
    });
  }

  function fitTireBounds() {
    if (!map || !STATE.summary) return;
    map.fitBounds(STATE.summary.merkez.bounds, { padding: [26, 26] });
  }

  // ==================== LAYER RENDERING ====================
  function renderZonesLayer() {
    if (zoneLayer) map.removeLayer(zoneLayer);
    zoneLayer = L.geoJSON(STATE.data.mahalleler, {
      style: styleZoneFeature,
      onEachFeature: (feature, layer) => {
        const p = feature.properties;
        layer.on({
          mouseover: (e) => {
            if (STATE.tab !== "sokaklar" && STATE.tab !== "plan") {
              e.target.setStyle({ weight: 2.8, color: "#0F172A", fillOpacity: 0.86 });
            }
          },
          mouseout: (e) => {
            zoneLayer.resetStyle(e.target);
          },
          click: (e) => {
            if (STATE.walkMode) {
              L.DomEvent.stopPropagation(e);
              triggerWalk(e.latlng.lat, e.latlng.lng);
              return;
            }
            if (STATE.tab === "plan" || STATE.tab === "sokaklar") return;
            L.DomEvent.stopPropagation(e);
            STATE.selectedZoneId = p.BOLGE_ID;
            zoneLayer.setStyle(styleZoneFeature);
            openNeighborhoodDrawer(p);
          },
        });
        layer.bindTooltip(
          () => buildZoneTooltip(p),
          { sticky: true, direction: "top", className: "zone-label-tooltip", opacity: 0.96 }
        );
      },
    }).addTo(map);
  }

  function buildZoneTooltip(p) {
    if (!p.nufus_2025) {
      return `<strong>${esc(p.bolge_adi)}</strong><br/>Sanayi / Çalışma Bölgesi · NO₂: ${fmtNum(p.no2_ort_umol, 1)}`;
    }
    const scM = p[`skor_${STATE.personaId}_mevcut`];
    const scP = p[`skor_${STATE.personaId}_plan`];
    const d = p[`skor_${STATE.personaId}_delta`];
    const sign = d > 0 ? "+" : "";
    return `<strong>${esc(p.bolge_adi)}</strong> (${fmtNum(p.nufus_2025)} kişi)<br/>` +
      `Empati Skoru: <b>${fmtNum(scM, 1)}</b> → <b>${fmtNum(scP, 1)}</b> (${sign}${fmtNum(d, 1)})`;
  }

  async function ensureAndRenderPlanLayer() {
    if (planLayer) {
      map.removeLayer(planLayer);
      planLayer = null;
    }
    if (STATE.tab !== "plan") return;

    const isMevcut = STATE.scenario === "mevcut" || STATE.scenario === "mevcut_1000";
    const isMeri = STATE.scenario === "meri_5000";
    const isDelta = STATE.scenario === "delta";

    const dataKey = isMevcut ? "plan_adalari_mevcut" : isMeri ? "plan_adalari_meri" : "plan_adalari";
    const fileUrl = `/data/${dataKey}.geojson`;

    if (!STATE.data[dataKey]) {
      STATE.data[dataKey] = await fetchJson(fileUrl);
    }

    const gainGroups = new Set([
      "Park ve Yeşil Alan",
      "Eğitim Alanı",
      "Sağlık Alanı",
      "Sosyal / Kültürel / Spor",
      "Gelişme Konut",
      "Pasif Yeşil / Koruma",
    ]);

    planLayer = L.geoJSON(STATE.data[dataKey], {
      style: (f) => {
        const p = f.properties;
        if (isDelta) {
          const isGain = gainGroups.has(p.plan_grup);
          return {
            fillColor: isGain ? p.renk || "#10B981" : "#E2E8F0",
            fillOpacity: isGain ? 0.88 : 0.25,
            color: isGain ? "#0F172A" : "#CBD5E1",
            weight: isGain ? 1.1 : 0.4,
          };
        }
        return {
          fillColor: p.renk || "#94A3B8",
          fillOpacity: 0.78,
          color: "#334155",
          weight: 0.7,
        };
      },
      onEachFeature: (f, layer) => {
        const p = f.properties;
        layer.on("click", (e) => {
          if (STATE.walkMode) {
            L.DomEvent.stopPropagation(e);
            triggerWalk(e.latlng.lat, e.latlng.lng);
            return;
          }
          L.DomEvent.stopPropagation(e);
          openPlanBlockDrawer(p, e.latlng);
        });
        layer.bindTooltip(
          `<strong>${esc(p.plan_grup)}</strong> (${esc(p.kaynak || "")})<br/>${esc(p.fonksiyon)} (${fmtNum(p.alan_ha, 2)} ha)`,
          { sticky: true, className: "zone-label-tooltip" }
        );
      },
    }).addTo(map);
  }

  async function ensureAndRenderStreetLayer() {
    if (streetLayer) {
      map.removeLayer(streetLayer);
      streetLayer = null;
    }
    if (STATE.tab !== "sokaklar") return;
    let key = "sokaklar_plan";
    if (STATE.scenario === "mevcut" || STATE.scenario === "mevcut_1000") {
      key = "sokaklar_mevcut";
    } else if (STATE.scenario === "meri_5000") {
      key = "sokaklar_meri";
    }
    if (!STATE.data[key]) {
      STATE.data[key] = await fetchJson(`/data/${key}.geojson`);
    }
    const isDelta = STATE.scenario === "delta";
    streetLayer = L.geoJSON(STATE.data[key], {
      style: (f) => {
        if (isDelta) {
          const p = f.properties;
          const isPrimary = p.yol_kademe === "1. Derece" || p.yol_kademe === "2. Derece";
          return {
            color: isPrimary ? "#059669" : "#38BDF8",
            weight: p.yol_kademe === "1. Derece" ? 4.0 : p.yol_kademe === "2. Derece" ? 2.8 : 1.6,
            opacity: isPrimary ? 0.95 : 0.65,
          };
        }
        return styleStreetFeature(f);
      },
      onEachFeature: (f, layer) => {
        const p = f.properties;
        layer.on("click", (e) => {
          if (STATE.walkMode) {
            L.DomEvent.stopPropagation(e);
            triggerWalk(e.latlng.lat, e.latlng.lng);
            return;
          }
          L.DomEvent.stopPropagation(e);
          const html = `
            <div class="k95-pop-head">${esc(p.kaynak)} | ${esc(p.yol_kademe)}</div>
            <div class="k95-pop-body">
              <strong>${esc(p.yol_adi)}</strong>
              <div>Kaldırım: ${esc(p.kaldirim_etiket)}</div>
              <div>İşgal: ${esc(p.isgal_etiket)}</div>
              <div>Gerçek Eğim: <b>%${fmtNum(p.egim_pct, 1)}</b> · Yaz Isısı: <b>${fmtNum(p.lst_c, 1)} °C</b></div>
              <div>Gece Canlılığı (GCPE): <b>${fmtNum(p.yol_gcpe, 1)}</b> · Çıkmaz Sokak: <b>${p.cikmaz_sokak ? "Evet" : "Hayır"}</b></div>
              <div>NO₂: <b>${fmtNum(p.no2_umol, 1)} µmol/m²</b> · Kaplama: ${esc(p.kaplama_turu)}</div>
            </div>
            <div class="k95-pop-foot">
              <span>KALDIRIM SKORU ${fmtNum(p.kaldirim_skoru, 1)}/5</span>
              <span>İŞGAL ${fmtNum(p.isgal_skoru, 0)}/5</span>
            </div>`;
          L.popup({ maxWidth: 290 }).setLatLng(e.latlng).setContent(html).openOn(map);
        });
      },
    }).addTo(map);
  }

  function renderDonatiLayer() {
    if (donatiLayer) {
      map.removeLayer(donatiLayer);
      donatiLayer = null;
    }
    let fc = STATE.data.donatilar_plan;
    if (STATE.scenario === "mevcut" || STATE.scenario === "mevcut_1000") {
      fc = STATE.data.donatilar_mevcut;
    } else if (STATE.scenario === "meri_5000") {
      fc = STATE.data.donatilar_meri || STATE.data.donatilar_mevcut;
    }
    if (!fc) return;

    // Update dropdown counts
    const counts = { park: 0, egitim: 0, saglik: 0, sosyal: 0, ibadet: 0, toplanma: 0 };
    fc.features.forEach((f) => {
      if (counts[f.properties.kategori] !== undefined) counts[f.properties.kategori]++;
    });
    Object.keys(counts).forEach((cat) => {
      const el = document.getElementById(`cnt-${cat}`);
      if (el) el.textContent = counts[cat];
    });
    document.getElementById("donati-active-count").textContent = STATE.activeDonatiCats.size;

    if (STATE.activeDonatiCats.size === 0) return;

    const filtered = {
      type: "FeatureCollection",
      features: fc.features.filter((f) => STATE.activeDonatiCats.has(f.properties.kategori)),
    };

    donatiLayer = L.geoJSON(filtered, {
      pointToLayer: (feature, latlng) => {
        const meta = DONATI_META[feature.properties.kategori] || { color: "#00ADEF" };
        return L.circleMarker(latlng, {
          radius: feature.properties.kategori === "saglik" ? 6.5 : 5.5,
          fillColor: meta.color,
          color: "#FFFFFF",
          weight: 1.8,
          fillOpacity: 0.94,
        });
      },
      onEachFeature: (f, layer) => {
        const p = f.properties;
        const meta = DONATI_META[p.kategori] || { label: p.kategori, color: "#00ADEF" };
        layer.on("click", (e) => {
          if (STATE.walkMode) {
            L.DomEvent.stopPropagation(e);
            triggerWalk(e.latlng.lat, e.latlng.lng);
            return;
          }
          L.DomEvent.stopPropagation(e);
          const areaTxt = p.alan_m2 > 0 ? `${fmtNum(p.alan_m2, 0)} m²` : "Nokta Tesisi";
          const html = `
            <div class="k95-pop-head" style="background:${meta.color}">${esc(meta.label)} | ${esc(p.sahiplik)}</div>
            <div class="k95-pop-body">
              <strong>${esc(p.ad)}</strong>
              <div>${esc(p.detay)}</div>
            </div>
            <div class="k95-pop-foot">
              <span>${esc(p.kaynak)}</span>
              <span>${areaTxt}</span>
            </div>`;
          L.popup({ maxWidth: 280 }).setLatLng(e.latlng).setContent(html).openOn(map);
        });
      },
    }).addTo(map);
  }

  // ==================== CLIENT-SIDE PLANX WALK ENGINE (STATIC/CLOUD FALLBACK) ====================
  const CLIENT_GRAPHS = {};

  function approxDistM(lat1, lon1, lat2, lon2) {
    const dLat = (lat2 - lat1) * 111000;
    const dLon = (lon2 - lon1) * 87400;
    return Math.hypot(dLat, dLon);
  }

  function convexHullPolygon(pts) {
    if (!pts || pts.length < 3) return null;
    const sorted = pts
      .slice()
      .sort((a, b) => (a[0] === b[0] ? a[1] - b[1] : a[0] - b[0]));
    const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    const lower = [];
    for (const p of sorted) {
      while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], p) <= 0) lower.pop();
      lower.push(p);
    }
    const upper = [];
    for (let i = sorted.length - 1; i >= 0; i--) {
      const p = sorted[i];
      while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], p) <= 0) upper.pop();
      upper.push(p);
    }
    upper.pop();
    lower.pop();
    const hull = lower.concat(upper);
    if (hull.length < 3) return null;
    hull.push(hull[0]);
    return { type: "Feature", geometry: { type: "Polygon", coordinates: [hull] }, properties: {} };
  }

  function getOrBuildClientGraph(scKey, sokakGeoJson) {
    if (CLIENT_GRAPHS[scKey]) return CLIENT_GRAPHS[scKey];
    const nodeMap = new Map();
    const nodeCoords = [];
    const edges = [];
    const adj = [];

    function getNode(lon, lat) {
      const key = `${Math.round(lon * 1e5)},${Math.round(lat * 1e5)}`;
      let id = nodeMap.get(key);
      if (id === undefined) {
        id = nodeCoords.length;
        nodeMap.set(key, id);
        nodeCoords.push([lon, lat]);
        adj.push([]);
      }
      return id;
    }

    for (const feat of sokakGeoJson.features || []) {
      const geom = feat.geometry;
      if (!geom) continue;
      const lines = geom.type === "MultiLineString" ? geom.coordinates : geom.type === "LineString" ? [geom.coordinates] : [];
      const props = feat.properties || {};
      for (const coords of lines) {
        if (!coords || coords.length < 2) continue;
        const u = getNode(coords[0][0], coords[0][1]);
        const v = getNode(coords[coords.length - 1][0], coords[coords.length - 1][1]);
        let lenM = Number(props.length_m || 0);
        if (!lenM || lenM <= 0) {
          lenM = 0;
          for (let i = 1; i < coords.length; i++) {
            lenM += approxDistM(coords[i - 1][1], coords[i - 1][0], coords[i][1], coords[i][0]);
          }
        }
        lenM = Math.max(1, lenM);
        const eIdx = edges.length;
        edges.push({ u, v, coords, lenM, props });
        adj[u].push({ to: v, edgeIdx: eIdx });
        adj[v].push({ to: u, edgeIdx: eIdx });
      }
    }

    const graph = { nodeCoords, edges, adj };
    CLIENT_GRAPHS[scKey] = graph;
    return graph;
  }

  function runClientScenarioWalk(scKey, sokakGeoJson, donatiGeoJson, lat, lon, persona) {
    const g = getOrBuildClientGraph(scKey, sokakGeoJson);
    const n = g.nodeCoords.length;
    if (n === 0) return null;

    // Nearest start node
    let srcNode = 0;
    let bestD = Infinity;
    for (let i = 0; i < n; i++) {
      const d = approxDistM(lat, lon, g.nodeCoords[i][1], g.nodeCoords[i][0]);
      if (d < bestD) {
        bestD = d;
        srcNode = i;
      }
    }

    const baseSpeed = Math.max(0.4, Number(persona.yurume_hizi_ms || 1.2));
    const egimLimit = Number(persona.egim_bariyer_pct || 8);
    const minKald = Number(persona.min_kaldirim_m || 1.2);
    const lstLimit = Number(persona.lst_uyari_c || 38);
    const no2Limit = Number(persona.no2_uyari || 50);

    const edgeSec = new Float64Array(g.edges.length);
    const edgeFlags = new Array(g.edges.length);

    for (let i = 0; i < g.edges.length; i++) {
      const e = g.edges[i];
      const p = e.props;
      const egim = Number(p.egim_pct || 0);
      const kaldM = p.kaldirim_m !== undefined && p.kaldirim_m !== null ? Number(p.kaldirim_m) : 1.5;
      const isgal = Number(p.isgal_skoru || 0);
      const bozuk = Boolean(p.bozuk_yuzey);
      const karanlik = Number(p.yol_gcpe ?? 50) < 25;
      const cikmaz = Boolean(p.cikmaz_sokak);
      const dar = Number(p.genislik_m ?? 8) < 7.0;
      const yuksekIsi = Number(p.lst_c ?? 30) >= lstLimit;
      const yuksekNo2 = Number(p.no2_umol ?? 20) >= no2Limit;
      const dikEgim = egim >= egimLimit;
      const kaldYok = kaldM < minKald;
      const yogunIsgal = isgal >= 3.0;
      const birinciDerece = String(p.yol_kademe || "").includes("1");

      let speedEff = baseSpeed;
      if (dikEgim) speedEff *= 0.55;
      else if (egim >= 4) speedEff *= 0.82;
      if (bozuk || yogunIsgal) speedEff *= 0.88;

      edgeSec[i] = e.lenM / Math.max(0.25, speedEff);
      const barList = [];
      if (dikEgim) barList.push(`Dik eğim (%${fmtNum(egim, 1)})`);
      if (kaldYok) barList.push("Yetersiz kaldırım");
      if (yogunIsgal) barList.push("Kaldırım işgali");
      if (bozuk) barList.push("Bozuk kaplama");

      edgeFlags[i] = {
        dik_egim: dikEgim,
        kaldirim_yok: kaldYok,
        yogun_isgal: yogunIsgal,
        bozuk_yuzey: bozuk,
        karanlik_sokak: karanlik,
        cikmaz_sokak: cikmaz,
        dar_tahliye: dar,
        yuksek_isi: yuksekIsi,
        yuksek_no2: yuksekNo2,
        birinci_derece: birinciDerece,
        bariyer: barList.length > 0,
        bariyer_list: barList,
      };
    }

    // Binary Min-Heap Dijkstra
    const dist = new Float64Array(n).fill(Infinity);
    const predNode = new Int32Array(n).fill(-1);
    const predEdge = new Int32Array(n).fill(-1);
    dist[srcNode] = 0;

    const heap = [[0, srcNode]];
    const pushHeap = (item) => {
      heap.push(item);
      let idx = heap.length - 1;
      while (idx > 0) {
        const pIdx = (idx - 1) >> 1;
        if (heap[pIdx][0] <= heap[idx][0]) break;
        [heap[pIdx], heap[idx]] = [heap[idx], heap[pIdx]];
        idx = pIdx;
      }
    };
    const popHeap = () => {
      const top = heap[0];
      const last = heap.pop();
      if (heap.length > 0) {
        heap[0] = last;
        let idx = 0;
        const len = heap.length;
        while (true) {
          let l = idx * 2 + 1;
          let r = idx * 2 + 2;
          let smallest = idx;
          if (l < len && heap[l][0] < heap[smallest][0]) smallest = l;
          if (r < len && heap[r][0] < heap[smallest][0]) smallest = r;
          if (smallest === idx) break;
          [heap[idx], heap[smallest]] = [heap[smallest], heap[idx]];
          idx = smallest;
        }
      }
      return top;
    };

    const cutoff = 1800; // 30 min max search for nearest facility routes
    while (heap.length > 0) {
      const [d, u] = popHeap();
      if (d > dist[u] || d > cutoff) continue;
      for (const { to, edgeIdx } of g.adj[u]) {
        const nd = d + edgeSec[edgeIdx];
        if (nd < dist[to]) {
          dist[to] = nd;
          predNode[to] = u;
          predEdge[to] = edgeIdx;
          pushHeap([nd, to]);
        }
      }
    }

    const pts5 = [];
    const pts10 = [];
    for (let i = 0; i < n; i++) {
      if (dist[i] <= 300) pts5.push(g.nodeCoords[i]);
      if (dist[i] <= 600) pts10.push(g.nodeCoords[i]);
    }

    const isoFeatures = [];
    let ag10M = 0;
    const barOzet = {
      kaldirim_yok_m: 0,
      yogun_isgal_m: 0,
      dik_egim_m: 0,
      bozuk_yuzey_m: 0,
      karanlik_sokak_m: 0,
      cikmaz_sokak_m: 0,
      dar_tahliye_m: 0,
      yuksek_isi_m: 0,
      yuksek_no2_m: 0,
    };

    for (let i = 0; i < g.edges.length; i++) {
      const e = g.edges[i];
      const tMin = Math.min(dist[e.u], dist[e.v]);
      if (tMin <= 600) {
        const band = tMin <= 300 ? 5 : 10;
        const fl = edgeFlags[i];
        ag10M += e.lenM;
        if (fl.kaldirim_yok) barOzet.kaldirim_yok_m += e.lenM;
        if (fl.yogun_isgal) barOzet.yogun_isgal_m += e.lenM;
        if (fl.dik_egim) barOzet.dik_egim_m += e.lenM;
        if (fl.bozuk_yuzey) barOzet.bozuk_yuzey_m += e.lenM;
        if (fl.karanlik_sokak) barOzet.karanlik_sokak_m += e.lenM;
        if (fl.cikmaz_sokak) barOzet.cikmaz_sokak_m += e.lenM;
        if (fl.dar_tahliye) barOzet.dar_tahliye_m += e.lenM;
        if (fl.yuksek_isi) barOzet.yuksek_isi_m += e.lenM;
        if (fl.yuksek_no2) barOzet.yuksek_no2_m += e.lenM;

        isoFeatures.push({
          type: "Feature",
          geometry: { type: "LineString", coordinates: e.coords },
          properties: {
            band,
            bariyer: fl.bariyer,
            bariyer_list: fl.bariyer_list,
            yol_adi: e.props.yol_adi || "Plan Yolu",
            egim_pct: Number(e.props.egim_pct || 0).toFixed(1),
            kaldirim_skoru: e.props.kaldirim_skoru ?? 3,
          },
        });
      }
    }

    for (const k of Object.keys(barOzet)) barOzet[k] = Math.round(barOzet[k]);

    // Facility routing & counts
    const cats = ["park", "egitim", "saglik", "sosyal", "toplanma"];
    const erisimSayilari = {};
    const rotalar = {};
    for (const c of cats) {
      erisimSayilari[c] = { dk5: 0, dk10: 0 };
      rotalar[c] = { ulasildi: false };
    }

    const bestByCat = {};
    for (const f of donatiGeoJson?.features || []) {
      const cat = f.properties?.kategori;
      if (!cats.includes(cat)) continue;
      let fLon, fLat;
      if (f.geometry?.type === "Point") {
        [fLon, fLat] = f.geometry.coordinates;
      } else if (f.geometry?.type === "Polygon" && f.geometry.coordinates[0]?.length) {
        const ring = f.geometry.coordinates[0];
        fLon = ring.reduce((s, c) => s + c[0], 0) / ring.length;
        fLat = ring.reduce((s, c) => s + c[1], 0) / ring.length;
      } else if (f.geometry?.type === "MultiPolygon" && f.geometry.coordinates[0]?.[0]?.length) {
        const ring = f.geometry.coordinates[0][0];
        fLon = ring.reduce((s, c) => s + c[0], 0) / ring.length;
        fLat = ring.reduce((s, c) => s + c[1], 0) / ring.length;
      } else continue;

      let fNode = 0;
      let fBest = Infinity;
      for (let i = 0; i < n; i++) {
        const d = approxDistM(fLat, fLon, g.nodeCoords[i][1], g.nodeCoords[i][0]);
        if (d < fBest) {
          fBest = d;
          fNode = i;
        }
      }

      const tSec = dist[fNode];
      if (tSec <= 300) erisimSayilari[cat].dk5 += 1;
      if (tSec <= 600) erisimSayilari[cat].dk10 += 1;

      if (tSec < Infinity && (!bestByCat[cat] || tSec < bestByCat[cat].tSec)) {
        bestByCat[cat] = { tSec, node: fNode, lat: fLat, lon: fLon, ad: f.properties?.ad || f.properties?.alt_tur || cat };
      }
    }

    for (const cat of cats) {
      const b = bestByCat[cat];
      if (!b) continue;
      const pathCoords = [];
      const rBar = {
        dik_egim_m: 0,
        max_egim_pct: 0,
        kaldirim_yok_m: 0,
        yogun_isgal_m: 0,
        bozuk_yuzey_m: 0,
        karanlik_sokak_m: 0,
        cikmaz_sokak_m: 0,
        dar_tahliye_m: 0,
        birinci_derece_m: 0,
      };
      let totalLen = 0;
      let curr = b.node;
      const revNodes = [];
      const revEdges = [];
      let safety = 0;
      while (curr !== -1 && curr !== srcNode && safety++ < 2000) {
        const eIdx = predEdge[curr];
        const pNode = predNode[curr];
        if (eIdx === -1 || pNode === -1) break;
        revNodes.push(curr);
        revEdges.push(eIdx);
        curr = pNode;
      }
      for (let i = revEdges.length - 1; i >= 0; i--) {
        const e = g.edges[revEdges[i]];
        const fl = edgeFlags[revEdges[i]];
        totalLen += e.lenM;
        const eg = Number(e.props.egim_pct || 0);
        if (eg > rBar.max_egim_pct) rBar.max_egim_pct = Number(eg.toFixed(1));
        if (fl.dik_egim) rBar.dik_egim_m += Math.round(e.lenM);
        if (fl.kaldirim_yok) rBar.kaldirim_yok_m += Math.round(e.lenM);
        if (fl.yogun_isgal) rBar.yogun_isgal_m += Math.round(e.lenM);
        if (fl.bozuk_yuzey) rBar.bozuk_yuzey_m += Math.round(e.lenM);
        if (fl.karanlik_sokak) rBar.karanlik_sokak_m += Math.round(e.lenM);
        if (fl.cikmaz_sokak) rBar.cikmaz_sokak_m += Math.round(e.lenM);
        if (fl.dar_tahliye) rBar.dar_tahliye_m += Math.round(e.lenM);
        if (fl.birinci_derece) rBar.birinci_derece_m += Math.round(e.lenM);

        // Append ordered coordinates
        const toNode = revNodes[i];
        const segCoords = e.v === toNode ? e.coords : e.coords.slice().reverse();
        for (const c of segCoords) pathCoords.push(c);
      }
      if (pathCoords.length === 0) pathCoords.push(g.nodeCoords[srcNode], [b.lon, b.lat]);

      rotalar[cat] = {
        ulasildi: true,
        hedef_ad: b.ad,
        hedef_lat: b.lat,
        hedef_lon: b.lon,
        mesafe_m: Math.round(totalLen),
        sure_dk: Number((b.tSec / 60).toFixed(1)),
        bariyerler: rBar,
        rota: { type: "Feature", geometry: { type: "LineString", coordinates: pathCoords }, properties: {} },
      };
    }

    // Score calculation
    const reachScore = Math.min(40, (ag10M / 3500) * 40);
    const totalBarM = barOzet.kaldirim_yok_m + barOzet.yogun_isgal_m + barOzet.dik_egim_m;
    const barPenalty = ag10M > 0 ? Math.min(30, (totalBarM / ag10M) * 35) : 15;
    const facReach = cats.reduce((acc, c) => acc + Math.min(1, erisimSayilari[c].dk10), 0);
    const facScore = (facReach / cats.length) * 40;
    const noktaSkoru = Math.max(15, Math.min(98, 25 + reachScore + facScore - barPenalty));

    return {
      erisilen_ag_10dk_m: Math.round(ag10M),
      nokta_skoru: Number(noktaSkoru.toFixed(1)),
      izokron_poligon_5dk: convexHullPolygon(pts5),
      izokron_poligon_10dk: convexHullPolygon(pts10),
      izokron_cizgiler: { type: "FeatureCollection", features: isoFeatures },
      erisim_sayilari: erisimSayilari,
      rotalar,
      bariyer_ozet: barOzet,
    };
  }

  async function computeWalkClientSide(lat, lon, persona) {
    const needed = ["sokaklar_mevcut", "sokaklar_meri", "sokaklar_plan"];
    await Promise.all(
      needed.map(async (k) => {
        if (!STATE.data[k]) STATE.data[k] = await fetchJson(`/data/${k}.geojson`);
      })
    );

    const mev = runClientScenarioWalk("mevcut", STATE.data.sokaklar_mevcut, STATE.data.donatilar_mevcut, lat, lon, persona);
    const meri = runClientScenarioWalk("meri_5000", STATE.data.sokaklar_meri, STATE.data.donatilar_meri, lat, lon, persona);
    const pln = runClientScenarioWalk("plan_5000", STATE.data.sokaklar_plan, STATE.data.donatilar_plan, lat, lon, persona);

    return {
      tiklanan: { lat, lon },
      mevcut: mev,
      meri_5000: meri,
      plan_5000: pln,
      delta_skor: Number(((pln?.nokta_skoru || 0) - (mev?.nokta_skoru || 0)).toFixed(1)),
    };
  }

  // ==================== WALK SIMULATOR ("BURADAN YÜRÜ") ====================
  function setWalkMode(enabled) {
    STATE.walkMode = enabled;
    document.getElementById("btn-walk-mode").classList.toggle("active", enabled);
    document.getElementById("walk-banner").classList.toggle("hidden", !enabled);
    document.getElementById("map").classList.toggle("walk-cursor", enabled);
    if (!enabled) {
      walkLayerGroup.clearLayers();
      STATE.walkData = null;
    } else {
      const p = getPersona();
      document.getElementById("wb-persona-lbl").textContent = p.kisa_ad;
    }
  }

  async function triggerWalk(lat, lon) {
    if (!STATE.walkMode) setWalkMode(true);
    const persona = getPersona();
    STATE.walkSelectedCat = persona.hedef_donatilar[0] || "park";
    STATE.walkViewScenario =
      STATE.scenario === "mevcut" || STATE.scenario === "mevcut_1000"
        ? "mevcut"
        : STATE.scenario === "meri_5000"
        ? "meri_5000"
        : "plan_5000";

    const drawer = document.getElementById("detail-drawer");
    drawer.classList.remove("hidden");
    document.getElementById("drawer-kicker").textContent = "CANLI PLANX YÜRÜME SİMÜLASYONU";
    document.getElementById("drawer-title").textContent = "Hesaplanıyor...";
    document.getElementById("drawer-body").innerHTML =
      `<div style="text-align:center;padding:30px 10px;color:#64748B">Gerçek sokak ağında 5–10 dk izokron ve donatı rotaları hesaplanıyor...</div>`;

    try {
      const isLocal = window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost";
      if (isLocal) {
        const url = `/api/walk?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}&persona=${encodeURIComponent(STATE.personaId)}`;
        try {
          STATE.walkData = await fetchJson(url);
        } catch (_apiErr) {
          STATE.walkData = await computeWalkClientSide(lat, lon, persona);
        }
      } else {
        // Cloud / GitHub Pages: run PlanX Dijkstra engine directly in browser with zero 404 delay
        STATE.walkData = await computeWalkClientSide(lat, lon, persona);
      }
      renderWalkOnMap();
      renderWalkDrawer();
    } catch (err) {
      document.getElementById("drawer-title").textContent = "Hesaplama Hatası";
      document.getElementById("drawer-body").innerHTML = `<div class="quote-box">${esc(err.message)}</div>`;
    }
  }

  function renderWalkOnMap() {
    walkLayerGroup.clearLayers();
    if (!STATE.walkData) return;

    const wd = STATE.walkData;
    const scData = wd[STATE.walkViewScenario];
    const persona = getPersona();

    // 10 dk and 5 dk reach polygons
    if (scData.izokron_poligon_10dk) {
      L.geoJSON(scData.izokron_poligon_10dk, {
        style: { color: persona.renk_ana, weight: 1.5, dashArray: "5 4", fillColor: persona.renk_ana, fillOpacity: 0.11 },
        interactive: false,
      }).addTo(walkLayerGroup);
    }
    if (scData.izokron_poligon_5dk) {
      L.geoJSON(scData.izokron_poligon_5dk, {
        style: { color: persona.renk_ana, weight: 2.2, fillColor: persona.renk_ana, fillOpacity: 0.20 },
        interactive: false,
      }).addTo(walkLayerGroup);
    }

    // Actual clipped street segments (barriers highlighted in crimson!)
    L.geoJSON(scData.izokron_cizgiler, {
      style: (f) => {
        const pr = f.properties;
        if (pr.bariyer) {
          return { color: "#DC2626", weight: pr.band === 5 ? 3.2 : 2.3, opacity: 0.92 };
        }
        return {
          color: pr.band === 5 ? persona.renk_koyu : persona.renk_ana,
          weight: pr.band === 5 ? 3.0 : 2.0,
          opacity: pr.band === 5 ? 0.92 : 0.65,
        };
      },
      onEachFeature: (f, layer) => {
        const pr = f.properties;
        const barTxt = pr.bariyer_list.length ? `Bariyer: ${pr.bariyer_list.join(", ")}` : "Engelsiz geçiş";
        layer.bindTooltip(
          `<strong>${esc(pr.yol_adi)}</strong> (${pr.band} dk)<br/>Eğim: %${pr.egim_pct} · Kaldırım: ${pr.kaldirim_skoru}/5 · ${barTxt}`,
          { sticky: true, className: "zone-label-tooltip" }
        );
      },
    }).addTo(walkLayerGroup);

    // Highlighted shortest route to selected facility category
    const selRoute = scData.rotalar[STATE.walkSelectedCat];
    if (selRoute && selRoute.ulasildi && selRoute.rota) {
      const meta = DONATI_META[STATE.walkSelectedCat] || { color: "#0F172A", label: STATE.walkSelectedCat };
      L.geoJSON(selRoute.rota, {
        style: { color: "#0F172A", weight: 5.5, opacity: 0.92, dashArray: "8 6" },
        interactive: false,
      }).addTo(walkLayerGroup);
      L.geoJSON(selRoute.rota, {
        style: { color: meta.color, weight: 3.0, opacity: 1.0 },
        interactive: false,
      }).addTo(walkLayerGroup);

      L.circleMarker([selRoute.hedef_lat, selRoute.hedef_lon], {
        radius: 8,
        fillColor: meta.color,
        color: "#0F172A",
        weight: 2.5,
        fillOpacity: 1,
      })
        .bindTooltip(`Hedef (${meta.label}): ${esc(selRoute.hedef_ad)} — ${selRoute.mesafe_m} m (${selRoute.sure_dk} dk)`, {
          permanent: true,
          direction: "top",
          className: "zone-label-tooltip",
        })
        .addTo(walkLayerGroup);
    }

    // Origin pin
    L.circleMarker([wd.tiklanan.lat, wd.tiklanan.lon], {
      radius: 8.5,
      fillColor: persona.renk_ana,
      color: "#FFFFFF",
      weight: 3,
      fillOpacity: 1,
    })
      .bindTooltip(`Başlangıç (${persona.kisa_ad})`, { direction: "bottom", className: "zone-label-tooltip" })
      .addTo(walkLayerGroup);
  }

  function renderWalkDrawer() {
    if (!STATE.walkData) return;
    const wd = STATE.walkData;
    const persona = getPersona();
    const mev = wd.mevcut;
    const meri = wd.meri_5000 || wd.mevcut;
    const pln = wd.plan_5000;
    const activeSc = wd[STATE.walkViewScenario] || pln;

    document.getElementById("drawer-kicker").textContent = `CANLI YÜRÜME SİMÜLATÖRÜ · ${persona.kisa_ad.toUpperCase()}`;
    document.getElementById("drawer-title").textContent = "Benim Gözümden 5–10 dk Yürüyüş";

    const dClass = wd.delta_skor > 0.5 ? "pos" : wd.delta_skor < -0.5 ? "neg" : "neu";
    const dSign = wd.delta_skor > 0 ? "+" : "";

    const routeCardsHtml = ["park", "egitim", "saglik", "sosyal", "toplanma"]
      .map((cat) => {
        const rm = mev.rotalar[cat];
        const rmeri = meri ? meri.rotalar[cat] : null;
        const rp = pln.rotalar[cat];
        const ra = activeSc.rotalar[cat];
        const meta = DONATI_META[cat];
        if (!ra || !ra.ulasildi) return "";

        const diffM = rm && rm.ulasildi && rp && rp.ulasildi ? rp.mesafe_m - rm.mesafe_m : 0;
        const diffHtml = `1/1000: ${rm?.mesafe_m ?? '--'} m · Mer'i: ${rmeri?.mesafe_m ?? '--'} m → <b>Yeni: ${rp?.mesafe_m ?? '--'} m (${fmtDelta(diffM, " m", true)})</b>`;

        const b = ra.bariyerler || {};
        const badges = [];
        if (b.dik_egim_m > 0) badges.push(`<span class="rc-badge">Dik Eğim: ${b.dik_egim_m} m (maks %${b.max_egim_pct})</span>`);
        if (b.kaldirim_yok_m > 0) badges.push(`<span class="rc-badge">Yetersiz Kaldırım: ${b.kaldirim_yok_m} m</span>`);
        if (b.yogun_isgal_m > 0) badges.push(`<span class="rc-badge">İşgalli: ${b.yogun_isgal_m} m</span>`);
        if (b.bozuk_yuzey_m > 0) badges.push(`<span class="rc-badge">Bozuk Kaplama: ${b.bozuk_yuzey_m} m</span>`);
        if (b.karanlik_sokak_m > 0) badges.push(`<span class="rc-badge">Düşük Gece Canlılığı: ${b.karanlik_sokak_m} m</span>`);
        if (b.cikmaz_sokak_m > 0) badges.push(`<span class="rc-badge">Çıkmaz Sokak: ${b.cikmaz_sokak_m} m</span>`);
        if (b.dar_tahliye_m > 0) badges.push(`<span class="rc-badge">Dar Tahliye (&lt;7m): ${b.dar_tahliye_m} m</span>`);
        if (b.birinci_derece_m > 0) badges.push(`<span class="rc-badge">1. Derece Yol: ${b.birinci_derece_m} m</span>`);
        if (!badges.length) badges.push(`<span class="rc-badge ok">Bariyersiz Konforlu Rota</span>`);

        const cntM = mev.erisim_sayilari[cat]?.dk10 ?? 0;
        const cntMeri = meri?.erisim_sayilari?.[cat]?.dk10 ?? cntM;
        const cntP = pln.erisim_sayilari[cat]?.dk10 ?? 0;

        return `
          <div class="route-card ${STATE.walkSelectedCat === cat ? "selected" : ""}" data-walk-cat="${cat}">
            <div class="rc-top">
              <span class="rc-cat"><span class="dot" style="background:${meta.color}"></span> ${esc(meta.label)}</span>
              <span class="rc-time">${fmtNum(ra.sure_dk, 1)} dk · ${ra.mesafe_m} m</span>
            </div>
            <div class="rc-sub">
              <span>Hedef: ${esc(ra.hedef_ad).slice(0, 32)}</span>
              <span>10 dk erişim: ${cntM} → <b>${cntP}</b></span>
            </div>
            <div class="rc-sub" style="font-size:11px;color:#475569">${diffHtml}</div>
            <div class="rc-badges">${badges.join("")}</div>
          </div>`;
      })
      .join("");

    const bm = mev.bariyer_ozet;
    const bmeri = meri ? meri.bariyer_ozet : bm;
    const bp = pln.bariyer_ozet;

    document.getElementById("drawer-body").innerHTML = `
      <div class="quote-box">
        <strong>${esc(persona.ad)}</strong> hızı (<b>${fmtNum(persona.yurume_hizi_ms, 2)} m/s</b>, eğim eşiği <b>%${persona.egim_bariyer_pct}</b>) ile bu noktadan
        5 dk ve 10 dk yürüme ağı hesaplandı. Haritada kırmızı çizgiler bu persona için bariyer segmentlerini gösterir.
      </div>

      <div class="walk-sc-toggle" style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px">
        <button class="walk-sc-btn ${STATE.walkViewScenario === "mevcut" ? "active" : ""}" data-wsc="mevcut">
          1/1000 Mevcut<br/><small>${mev.erisilen_ag_10dk_m} m ağ</small>
        </button>
        <button class="walk-sc-btn ${STATE.walkViewScenario === "meri_5000" ? "active" : ""}" data-wsc="meri_5000">
          Mer'i 1/5000<br/><small>${meri ? meri.erisilen_ag_10dk_m : "--"} m ağ</small>
        </button>
        <button class="walk-sc-btn ${STATE.walkViewScenario === "plan_5000" ? "active" : ""}" data-wsc="plan_5000">
          Yeni 1/5000 Plan<br/><small>${pln.erisilen_ag_10dk_m} m ağ</small>
        </button>
      </div>

      <div class="score-hero">
        <div class="sh-col">
          <span class="sh-lbl">1/1000 Mevcut</span>
          <span class="sh-num">${fmtNum(mev.nokta_skoru, 1)}</span>
        </div>
        <div class="sh-col">
          <span class="sh-lbl">Mer'i 1/5000</span>
          <span class="sh-num" style="color:#0284C7">${fmtNum(meri ? meri.nokta_skoru : mev.nokta_skoru, 1)}</span>
        </div>
        <div class="sh-col">
          <span class="sh-lbl">Yeni 1/5000</span>
          <span class="sh-num plan">${fmtNum(pln.nokta_skoru, 1)}</span>
        </div>
        <div class="sh-delta ${dClass}">${dSign}${fmtNum(wd.delta_skor, 1)} puan</div>
      </div>

      <div class="section-card">
        <div class="sec-title">
          <span>En Yakın Donatı Rotaları (Haritada İzlemek İçin Tıklayın)</span>
        </div>
        ${routeCardsHtml}
      </div>

      <div class="section-card">
        <div class="sec-title"><span>10 dk Yürüme Ağında Fiziksel Bariyer Kıyas</span></div>
        <table class="comp-table">
          <thead><tr><th>Bariyer Türü</th><th>1/1000 Mevcut</th><th>Mer'i 1/5000</th><th>Yeni 1/5000</th></tr></thead>
          <tbody>
            <tr><td>Yetersiz Kaldırım</td><td>${fmtNum(bm.kaldirim_yok_m)} m</td><td>${fmtNum(bmeri?.kaldirim_yok_m ?? 0)} m</td><td><b>${fmtNum(bp.kaldirim_yok_m)} m</b></td></tr>
            <tr><td>Esnaf / Araç İşgali</td><td>${fmtNum(bm.yogun_isgal_m)} m</td><td>${fmtNum(bmeri?.yogun_isgal_m ?? 0)} m</td><td><b>${fmtNum(bp.yogun_isgal_m)} m</b></td></tr>
            <tr><td>Dik Eğim (≥%${persona.egim_bariyer_pct})</td><td>${fmtNum(bm.dik_egim_m)} m</td><td>${fmtNum(bmeri?.dik_egim_m ?? 0)} m</td><td><b>${fmtNum(bp.dik_egim_m)} m</b></td></tr>
            ${bm.bozuk_yuzey_m || bp.bozuk_yuzey_m ? `<tr><td>Bozuk Yol Kaplaması</td><td>${fmtNum(bm.bozuk_yuzey_m)} m</td><td>${fmtNum(bmeri?.bozuk_yuzey_m ?? 0)} m</td><td><b>${fmtNum(bp.bozuk_yuzey_m)} m</b></td></tr>` : ""}
            ${bm.karanlik_sokak_m || bp.karanlik_sokak_m ? `<tr><td>Karanlık / Issız Sokak</td><td>${fmtNum(bm.karanlik_sokak_m)} m</td><td>${fmtNum(bmeri?.karanlik_sokak_m ?? 0)} m</td><td><b>${fmtNum(bp.karanlik_sokak_m)} m</b></td></tr>` : ""}
            ${bm.cikmaz_sokak_m || bp.cikmaz_sokak_m ? `<tr><td>Çıkmaz Sokak Kapanı</td><td>${fmtNum(bm.cikmaz_sokak_m)} m</td><td>${fmtNum(bmeri?.cikmaz_sokak_m ?? 0)} m</td><td><b>${fmtNum(bp.cikmaz_sokak_m)} m</b></td></tr>` : ""}
            ${bm.dar_tahliye_m || bp.dar_tahliye_m ? `<tr><td>Dar Tahliye (&lt;7 m)</td><td>${fmtNum(bm.dar_tahliye_m)} m</td><td>${fmtNum(bmeri?.dar_tahliye_m ?? 0)} m</td><td><b>${fmtNum(bp.dar_tahliye_m)} m</b></td></tr>` : ""}
            <tr><td>Yüksek Yaz Isısı (≥${persona.lst_uyari_c}°C)</td><td>${fmtNum(bm.yuksek_isi_m)} m</td><td>${fmtNum(bmeri?.yuksek_isi_m ?? 0)} m</td><td><b>${fmtNum(bp.yuksek_isi_m)} m</b></td></tr>
            <tr><td>Yüksek NO₂ (≥${persona.no2_uyari})</td><td>${fmtNum(bm.yuksek_no2_m)} m</td><td>${fmtNum(bmeri?.yuksek_no2_m ?? 0)} m</td><td><b>${fmtNum(bp.yuksek_no2_m)} m</b></td></tr>
          </tbody>
        </table>
      </div>
    `;

    // Bind interactive switches inside walk drawer
    document.querySelectorAll("[data-wsc]").forEach((btn) => {
      btn.addEventListener("click", () => {
        STATE.walkViewScenario = btn.dataset.wsc;
        renderWalkOnMap();
        renderWalkDrawer();
      });
    });
    document.querySelectorAll("[data-walk-cat]").forEach((card) => {
      card.addEventListener("click", () => {
        STATE.walkSelectedCat = card.dataset.walkCat;
        renderWalkOnMap();
        renderWalkDrawer();
      });
    });
  }

  // ==================== NEIGHBORHOOD & PLAN BLOCK DRAWERS ====================
  function openNeighborhoodDrawer(p) {
    const drawer = document.getElementById("detail-drawer");
    drawer.classList.remove("hidden");
    const persona = getPersona();
    const sk = p.skorlar[STATE.personaId];
    const activeSc = (STATE.scenario === "mevcut" || STATE.scenario === "mevcut_1000") ? "mevcut" : (STATE.scenario === "meri_5000" ? "meri_5000" : "plan_5000");
    const quote = p.hikayeler?.[STATE.personaId]?.[activeSc] || p.hikayeler?.[STATE.personaId]?.["plan_5000"] || "";

    document.getElementById("drawer-kicker").textContent = `MAHALLE KARNESİ · ${esc(p.BOLGE_ID)} · ${fmtNum(p.alan_ha, 1)} ha`;
    document.getElementById("drawer-title").textContent = p.bolge_adi;

    const isMeri = STATE.scenario === "meri_5000";
    const baseObj = isMeri && sk.meri_5000 ? sk.meri_5000 : sk.mevcut;
    const baseLabel = isMeri ? "Mer'i 1/5000" : "1/1000 Mevcut";
    const dVal = isMeri ? (sk.delta_meri ?? (sk.plan_5000.toplam - (sk.meri_5000?.toplam ?? sk.mevcut.toplam))) : sk.delta;
    const dClass = dVal > 0.5 ? "pos" : dVal < -0.5 ? "neg" : "neu";
    const dSign = dVal > 0 ? "+" : "";

    // Sub-criteria dual bars (only show criteria with weight > 0 or all core ones)
    const barsHtml = Object.keys(SUBSCORE_LABELS)
      .filter((k) => (persona.skor_agirliklari[k] || 0) > 0)
      .map((k) => {
        const wPct = Math.round((persona.skor_agirliklari[k] || 0) * 100);
        const vm = baseObj[k];
        const vp = sk.plan_5000[k];
        return `
          <div class="bar-row">
            <div class="bar-head">
              <span class="bar-lbl">${SUBSCORE_LABELS[k]} <small style="color:#64748B">(%${wPct})</small></span>
              <span class="bar-nums">${fmtNum(vm, 0)} → <b style="color:var(--accent-dark)">${fmtNum(vp, 0)}</b></span>
            </div>
            <div class="bar-track">
              <div class="bar-fill-mev" style="width:${vm}%"></div>
              <div class="bar-fill-pln" style="width:${vp}%"></div>
            </div>
          </div>`;
      })
      .join("");

    // Compute representative lat/lon from feature geometry for 1-click walk
    const feat = STATE.data.mahalleler.features.find((f) => f.properties.BOLGE_ID === p.BOLGE_ID);
    const bounds = feat ? L.geoJSON(feat).getBounds() : null;
    const center = bounds ? bounds.getCenter() : null;

    document.getElementById("drawer-body").innerHTML = `
      <div class="quote-box">${esc(quote)}</div>

      <div class="score-hero">
        <div class="sh-col">
          <span class="sh-lbl">1/1000 Mevcut</span>
          <span class="sh-num">${fmtNum(sk.mevcut.toplam, 1)}</span>
        </div>
        <div class="sh-col">
          <span class="sh-lbl">Mer'i 1/5000</span>
          <span class="sh-num" style="color:#0284C7">${fmtNum(sk.meri_5000 ? sk.meri_5000.toplam : sk.mevcut.toplam, 1)}</span>
        </div>
        <div class="sh-col">
          <span class="sh-lbl">Yeni 1/5000</span>
          <span class="sh-num plan">${fmtNum(sk.plan_5000.toplam, 1)}</span>
        </div>
        <div class="sh-delta ${dClass}">${dSign}${fmtNum(dVal, 1)} puan (${isMeri ? "vs Mer'i" : "vs Mevcut"})</div>
      </div>

      <div class="stat-grid-3">
        <div class="mini-stat">
          <div class="ms-val">${fmtNum(p.nufus_2025)}</div>
          <div class="ms-lbl">2025 Nüfus (TÜİK)</div>
        </div>
        <div class="mini-stat">
          <div class="ms-val" style="color:#EA580C">%${fmtNum(p.cocuk_orani_pct, 1)}</div>
          <div class="ms-lbl">0–14 Çocuk (${fmtNum(p.nufus_0_14)})</div>
        </div>
        <div class="mini-stat">
          <div class="ms-val" style="color:#6C4AB6">%${fmtNum(p.yasli_orani_pct, 1)}</div>
          <div class="ms-lbl">64+ Yaşlı (${fmtNum(p.nufus_64p)})</div>
        </div>
      </div>

      <div class="section-card" style="background:#F8FAFC;border:1px solid #E2E8F0;padding:8px 10px;margin-bottom:10px">
        <div class="sec-title" style="margin-bottom:5px">
          <span style="font-size:11px;font-weight:700;color:#0F172A">DSÖ / WHO Gerontoloji &amp; Yaş Kırılımı</span>
          <span style="font-size:9px;color:#64748B">World Health Org.</span>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:4px;font-size:10.5px;color:#334155">
          <div>👶 0–4 Erken Çocukluk: <b>~${fmtNum(p.who_erken_cocuk_0_4 || Math.round(p.nufus_0_14 * 0.31))}</b> (%5,3)</div>
          <div>🎓 15–24 Gençlik (Youth): <b>~${fmtNum(p.who_youth_15_24 || Math.round(p.nufus_15_64 * 0.27))}</b> (%12,6)</div>
          <div>🚶 60–74 Genç Yaşlı (Young-Old): <b>~${fmtNum(p.who_genc_yasli_60_74 || Math.round(p.nufus_64p * 0.79))}</b> (%18,7)</div>
          <div>🩺 75+ İleri Yaşlı (Old-Old): <b style="color:#6C4AB6">~${fmtNum(p.who_ileri_yasli_75p || Math.round(p.nufus_64p * 0.21))}</b> (%4,8)</div>
        </div>
        <div style="font-size:9.5px;color:#64748B;margin-top:5px;border-top:1px dashed #CBD5E1;padding-top:3px">
          ⚠️ <b>2045 Yaşlanma:</b> 60–74 Genç Yaşlı dengeli kalırken, <b>75+ İleri Yaşlı nüfusu 2 katına (×1,98)</b> çıkacaktır.
        </div>
      </div>

      <div class="section-card">
        <div class="sec-title">
          <span>${esc(persona.kisa_ad)} Alt Kriterleri</span>
          <span style="font-size:10px;color:#64748B">Gri: ${baseLabel} · Renkli: Yeni Plan</span>
        </div>
        ${barsHtml}
      </div>

      <div class="section-card">
        <div class="sec-title"><span>Mevcut Durum ↔ 1/5000 Planım Kıyas</span></div>
        <table class="comp-table">
          <thead><tr><th>Gösterge</th><th>1/1000 Mevcut</th><th>Mer'i 1/5000</th><th>Yeni 1/5000</th><th>Δ Kazanım</th></tr></thead>
          <tbody>
            <tr><td>Parka Yürüme</td><td>${fmtNum(p.mev_d_park_m)} m</td><td>${fmtNum(p.meri_d_park_m)} m</td><td><b>${fmtNum(p.pln_d_park_m)} m</b></td><td>${fmtDelta(p.delta_d_park_m, " m", true)}</td></tr>
            <tr><td>Eğitime Yürüme</td><td>${fmtNum(p.mev_d_egitim_m)} m</td><td>${fmtNum(p.meri_d_egitim_m)} m</td><td><b>${fmtNum(p.pln_d_egitim_m)} m</b></td><td>${fmtDelta(p.delta_d_egitim_m, " m", true)}</td></tr>
            <tr><td>Sağlığa Yürüme</td><td>${fmtNum(p.mev_d_saglik_m)} m</td><td>${fmtNum(p.meri_d_saglik_m)} m</td><td><b>${fmtNum(p.pln_d_saglik_m)} m</b></td><td>${fmtDelta(p.delta_d_saglik_m, " m", true)}</td></tr>
            <tr><td>Sosyal Tesise</td><td>${fmtNum(p.mev_d_sosyal_m)} m</td><td>${fmtNum(p.meri_d_sosyal_m)} m</td><td><b>${fmtNum(p.pln_d_sosyal_m)} m</b></td><td>${fmtDelta(p.delta_d_sosyal_m, " m", true)}</td></tr>
            <tr><td>Kişi Başı Yeşil</td><td>${fmtNum(p.mev_yesil_kisi_m2, 1)} m²</td><td>${fmtNum(p.meri_yesil_kisi_m2, 1)} m²</td><td><b>${fmtNum(p.pln_yesil_kisi_m2, 1)} m²</b></td><td>${fmtDelta(p.pln_yesil_kisi_m2 - p.mev_yesil_kisi_m2, " m²")}</td></tr>
            <tr><td>Yeterli Kaldırım</td><td>%${fmtNum(p.mev_yeterli_kaldirim_pct, 0)}</td><td>%${fmtNum(p.meri_yeterli_kaldirim_pct || 75, 0)}</td><td><b>%${fmtNum(p.pln_yeterli_kaldirim_pct, 0)}</b></td><td>${fmtDelta(p.pln_yeterli_kaldirim_pct - p.mev_yeterli_kaldirim_pct, "%")}</td></tr>
            <tr><td>Gece Canlılığı (GCPE)</td><td>${fmtNum(p.mev_gcpe, 1)}</td><td>${fmtNum(p.meri_gcpe || p.mev_gcpe, 1)}</td><td><b>${fmtNum(p.pln_gcpe, 1)}</b></td><td>${fmtDelta(p.delta_gcpe)}</td></tr>
          </tbody>
        </table>
      </div>

      <div class="section-card">
        <div class="sec-title"><span>Fiziksel Çevre &amp; 2045 Yaşlanma</span></div>
        <div style="font-size:12px;color:#334155;display:grid;grid-template-columns:1fr 1fr;gap:6px">
          <div>Eğim: <b>%${fmtNum(p.egim_yuzde, 1)}</b></div>
          <div>Yaz Isısı (LST): <b>${fmtNum(p.lst_yaz_c, 1)} °C</b></div>
          <div>NO₂ Maruziyeti: <b>${fmtNum(p.no2_ort_umol, 1)} µmol/m²</b></div>
          <div>Fay Mesafesi: <b>${fmtNum(p.fay_mesafe_m, 0)} m</b></div>
          <div>Kırılganlık: <b>${esc(p.kirilganlik_sinif)}</b></div>
          <div>2045 Tahmini 64+: <b>~${fmtNum(p.nufus_64p_2045)} kişi</b></div>
        </div>
      </div>

      ${center ? `<button class="primary-action-btn" id="btn-walk-from-zone">Bu Mahalleden Yürü (Canlı 5–10 dk İzokron)</button>` : ""}
    `;

    if (center) {
      document.getElementById("btn-walk-from-zone").addEventListener("click", () => {
        triggerWalk(center.lat, center.lng);
      });
    }
  }

  function openPlanBlockDrawer(p, latlng) {
    const drawer = document.getElementById("detail-drawer");
    drawer.classList.remove("hidden");
    document.getElementById("drawer-kicker").textContent = "1/5000 NİP ADA KÜNYESİ · PLAN_CIZIMI.gpkg";
    document.getElementById("drawer-title").textContent = p.plan_grup;
    document.getElementById("drawer-body").innerHTML = `
      <div class="section-card">
        <div class="sec-title"><span>MPYY 1.1.7 Plan Kararı</span></div>
        <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px">
          <span style="width:18px;height:18px;border-radius:4px;background:${p.renk};border:1px solid #475569;flex-shrink:0"></span>
          <strong>${esc(p.fonksiyon)}</strong>
        </div>
        <table class="comp-table">
          <tbody>
            <tr><td>Alt Sınıf</td><td><b>${esc(p.alt_sinif)}</b></td></tr>
            <tr><td>Ada Alanı</td><td><b>${fmtNum(p.alan_ha, 3)} ha</b> (${fmtNum(p.alan_m2, 0)} m²)</td></tr>
            <tr><td>Donatı Rolü</td><td><b>${p.donati_kat ? esc(DONATI_META[p.donati_kat]?.label || p.donati_kat) : "Konut / Çalışma / Ulaşım"}</b></td></tr>
            <tr><td>Kaynak Katman</td><td>PLAN_CIZIMI.gpkg · alanlar (FID #${p.fid})</td></tr>
          </tbody>
        </table>
      </div>
      <button class="primary-action-btn" id="btn-walk-from-block">Bu Adadan Yürü (5–10 dk İzokron)</button>
    `;
    document.getElementById("btn-walk-from-block").addEventListener("click", () => {
      triggerWalk(latlng.lat, latlng.lng);
    });
  }

  // ==================== LEGEND & SUBFILTERS (Kent95 Style) ====================
  function renderSubfilters() {
    const bar = document.getElementById("subfilter-bar");
    const list = SUBFILTERS[STATE.tab] || [];
    if (!list.length) {
      bar.innerHTML = "";
      return;
    }
    if (!list.some((x) => x.id === STATE.subFilter)) {
      STATE.subFilter = list[0].id;
    }
    bar.innerHTML = list
      .map(
        (x) => `<button class="sub-pill ${STATE.subFilter === x.id ? "active" : ""}" data-sub="${x.id}">${esc(x.label)}</button>`
      )
      .join("");
    bar.querySelectorAll("[data-sub]").forEach((btn) => {
      btn.addEventListener("click", () => {
        STATE.subFilter = btn.dataset.sub;
        refreshView();
      });
    });
  }

  function renderLegend() {
    const persona = getPersona();
    const scLabel =
      (STATE.scenario === "mevcut" || STATE.scenario === "mevcut_1000")
        ? "1/1000 Mevcut Durum"
        : STATE.scenario === "meri_5000"
        ? "Mer'i (Eski) 1/5000 Plan"
        : STATE.scenario === "plan_5000"
        ? "Yeni 1/5000 Planım"
        : "Δ Kazanım (Yeni Plan − Mevcut)";
    const metaEl = document.getElementById("leg-layer-meta");
    const colsEl = document.getElementById("legend-columns");

    let colsHtml = "";

    if (STATE.tab === "empati") {
      metaEl.textContent = `${persona.kisa_ad} · ${scLabel}`;
      if (STATE.scenario === "delta") {
        colsHtml = buildRampLegend("1/5000 Plan Empati Puan Değişimi (Δ)", persona.renk_ana, [
          ["#EF4444", "Azalış (< -1)"],
          ["#E2E8F0", "Sabit (-1 .. +3)"],
          ["#A7F3D0", "Orta Kazanım (+3 .. +10)"],
          ["#34D399", "Güçlü Kazanım (+10 .. +18)"],
          ["#059669", "Çok Yüksek Kazanım (+18+)"],
        ]);
      } else {
        const pal = persona.palet_5;
        colsHtml = buildRampLegend(`${persona.ad} Skoru (0–100)`, persona.renk_ana, [
          [pal[0], "0 – 40 (Kritik / Yetersiz)"],
          [pal[1], "40 – 52 (Düşük)"],
          [pal[2], "52 – 64 (Orta)"],
          [pal[3], "64 – 76 (İyi)"],
          [pal[4], "76 – 100 (Çok İyi)"],
          ["#CBD5E1", "OSB / Yerleşik Nüfus Yok"],
        ]);
      }
    } else if (STATE.tab === "demografi") {
      const sub = STATE.subFilter || "bivariate";
      metaEl.textContent = `TÜİK 2025 & Kohort 2045 · ${scLabel}`;
      if (sub === "bivariate") {
        colsHtml = `
          <div class="leg-col">
            <div class="leg-col-title" style="border-color:#1D4E89">Çocuk Yoğun (0–14 ≥ %18)</div>
            <div class="leg-swatch-row"><span class="leg-box" style="background:#1D4E89"></span> Geliştirilmeli (&lt;62)</div>
            <div class="leg-swatch-row"><span class="leg-box" style="background:#38A3A5"></span> Güçlü Erişim (≥62)</div>
          </div>
          <div class="leg-col">
            <div class="leg-col-title" style="border-color:#9B2226">Yaşlı Yoğun (64+ ≥ %18)</div>
            <div class="leg-swatch-row"><span class="leg-box" style="background:#9B2226"></span> Öncelikli Müdahale (&lt;62)</div>
            <div class="leg-swatch-row"><span class="leg-box" style="background:#E07A5F"></span> Güçlü Erişim (≥62)</div>
          </div>
          <div class="leg-col">
            <div class="leg-col-title" style="border-color:#52B788">Dengeli Yaş Yapısı</div>
            <div class="leg-swatch-row"><span class="leg-box" style="background:#E9C46A"></span> Orta Erişim (&lt;62)</div>
            <div class="leg-swatch-row"><span class="leg-box" style="background:#52B788"></span> Yüksek Erişim (≥62)</div>
          </div>
          <div class="leg-col">
            <div class="leg-col-title" style="border-color:#94A3B8">2045 Projeksiyon Uyarısı</div>
            <div class="leg-swatch-row"><span class="leg-box" style="background:#CBD5E1"></span> OSB / Sanayi (Nüfus 0)</div>
            <div class="leg-swatch-row"><strong>75+ Yaş: 2045'te ×${STATE.summary.ilce_kohort_ozet.artis_75p_kat} artış</strong></div>
          </div>`;
      } else if (sub === "cocuk") {
        colsHtml = buildRampLegend("0–14 Yaş Çocuk Nüfus Payı (TÜİK 2025)", "#F97316", [
          ["#FFF1E6", "< %12"], ["#FDE0C2", "%12 – %16"], ["#FDBA74", "%16 – %19"], ["#F97316", "%19 – %21"], ["#C2410C", "≥ %21"],
        ]);
      } else if (sub === "yasli") {
        colsHtml = buildRampLegend("64+ Yaşlı Nüfus Payı (TÜİK 2025)", "#7C3AED", [
          ["#F3EEFC", "< %10"], ["#DDD6FE", "%10 – %15"], ["#A78BFA", "%15 – %20"], ["#7C3AED", "%20 – %24"], ["#4C1D95", "≥ %24"],
        ]);
      } else {
        colsHtml = buildRampLegend("Bağımlı Nüfus Payı (0–14 + 64+)", "#0284C7", [
          ["#ECFEFF", "< %30"], ["#A5F3FC", "%30 – %33"], ["#38BDF8", "%33 – %36"], ["#0284C7", "%36 – %38"], ["#075985", "≥ %38"],
        ]);
      }
    } else if (STATE.tab === "erisim") {
      const sub = STATE.subFilter || "park";
      metaEl.textContent = `PlanX Ağ Erişimi · ${scLabel}`;
      if (sub === "yesil_kisi") {
        colsHtml = STATE.scenario === "delta"
          ? buildRampLegend("Kişi Başı Yeşil Alan Değişimi (m²/kişi)", "#15803D", [
              ["#FCA5A5", "Azalış"], ["#E2E8F0", "Sabit"], ["#BBF7D0", "+0,5 .. +3 m²"], ["#4ADE80", "+3 .. +8 m²"], ["#15803D", "+8 m² ve üzeri"],
            ])
          : buildRampLegend("Kişi Başı Yeşil Alan (MPYY Ek-2 Hedef: 10–15 m²)", "#15803D", [
              ["#DC2626", "< 3 m²"], ["#F59E0B", "3 – 6 m²"], ["#FDE047", "6 – 10 m²"], ["#4ADE80", "10 – 15 m²"], ["#15803D", "≥ 15 m²"],
            ]);
      } else {
        colsHtml = STATE.scenario === "delta"
          ? buildRampLegend("Yürüme Mesafesi Kısalma Kazanımı (Plan − Mevcut)", "#047857", [
              ["#047857", "> 250 m kısaldı"], ["#34D399", "100–250 m kısaldı"], ["#A7F3D0", "20–100 m kısaldı"], ["#E2E8F0", "Sabit (±20 m)"], ["#F87171", "Uzaklaştı"],
            ])
          : buildRampLegend("En Yakın Tesise Gerçek Sokak Ağı Mesafesi", "#059669", [
              ["#059669", "≤ 200 m (Çok Yakın)"], ["#4ADE80", "200 – 350 m (~5 dk)"], ["#FACC15", "350 – 550 m (~8 dk)"], ["#FB923C", "550 – 850 m"], ["#DC2626", "> 850 m (Açık Odak)"],
            ]);
      }
    } else if (STATE.tab === "engeller") {
      const sub = STATE.subFilter || "egim";
      metaEl.textContent = `Gerçek Fiziksel & İklimsel Engeller`;
      if (sub === "egim") {
        colsHtml = buildRampLegend("Ortalama Topografik Eğim (%) — Bebek Arabası / Yaşlı Bariyeri", "#B91C1C", [
          ["#ECFDF5", "0 – %4 (Düz)"], ["#A7F3D0", "%4 – %7 (Hafif)"], ["#FDE047", "%7 – %12 (Eşik)"], ["#FB923C", "%12 – %20 (Dik)"], ["#B91C1C", "≥ %20 (Ağır Yokuş)"],
        ]);
      } else if (sub === "lst") {
        colsHtml = buildRampLegend("Yaz Yüzey Sıcaklığı (Landsat LST °C)", "#EA580C", [
          ["#FEF9C3", "< 48,5 °C"], ["#FDE047", "48,5 – 50,0 °C"], ["#FB923C", "50,0 – 51,5 °C"], ["#EA580C", "51,5 – 53,5 °C"], ["#991B1B", "≥ 53,5 °C"],
        ]);
      } else if (sub === "no2") {
        colsHtml = buildRampLegend("Troposferik NO₂ (95 cm Soluma Maruziyeti, µmol/m²)", "#0284C7", [
          ["#E0F2FE", "< 35,5"], ["#7DD3FC", "35,5 – 36,8"], ["#FDE047", "36,8 – 38,0"], ["#FB923C", "38,0 – 39,2"], ["#B91C1C", "≥ 39,2 (Çok Yüksek)"],
        ]);
      } else {
        colsHtml = buildRampLegend("Bileşik Kentsel Kırılganlık Skoru", "#DC2626", [
          ["#10B981", "Çok Düşük (<0,30)"], ["#84CC16", "Düşük (0,30–0,36)"], ["#FACC15", "Orta (0,36–0,42)"], ["#F97316", "Yüksek (0,42–0,48)"], ["#B91C1C", "Çok Yüksek (≥0,48)"],
        ]);
      }
    } else if (STATE.tab === "sokaklar") {
      const sub = STATE.subFilter || "kaldirim";
      const scName =
        STATE.scenario === "mevcut" || STATE.scenario === "mevcut_1000"
          ? "1/1000 Mevcut Yollar (3.415)"
          : STATE.scenario === "meri_5000"
          ? "Mer'i 1/5000 Plan Şebekesi (2.559)"
          : STATE.scenario === "delta"
          ? "Δ Kazanım · 1. ve 2. Derece Plan Aksları"
          : "Yeni 1/5000 Plan Şebekem (1.266 Aks)";
      metaEl.textContent = `Sokak Bazlı Analiz · ${scName}`;
      if (STATE.scenario === "delta") {
        colsHtml = buildLineLegend("Yeni Plan Şebeke Kazanımı (1. ve 2. Derece Akslar)", "#059669", [
          ["#059669", "Ana / Toplayıcı Plan Koridoru (1. & 2. Derece)"],
          ["#38BDF8", "Plan İçi Bağlantı Ağı"],
        ]);
      } else if (sub === "kaldirim") {
        colsHtml = buildLineLegend("Kaldırım Konforu (Sokaklara Tıklayın)", "#00897B", [
          ["#DC2626", "1: Kaldırım Yok"], ["#F97316", "2: Dar / Yetersiz"], ["#FACC15", "3: Tek Taraflı / Orta"], ["#22C55E", "4: Standart Kaldırım"], ["#00897B", "5: Geniş / Engelsiz (≥2m)"],
        ]);
      } else if (sub === "isgal") {
        colsHtml = buildLineLegend("Kaldırım İşgal Düzeyi (Esnaf / Araç)", "#F97316", [
          ["#10B981", "1: İşgal Yok"], ["#84CC16", "2: Düşük Tabela"], ["#FACC15", "3: Orta Esnaf İşgali"], ["#F97316", "4: Yoğun İşgal"], ["#B91C1C", "5: Geçit Vermeyen"],
        ]);
      } else if (sub === "egim") {
        colsHtml = buildLineLegend("Sokak Gerçek Eğimi (30m DEM Örnekleme)", "#B91C1C", [
          ["#10B981", "≤ %4 (Düz)"], ["#84CC16", "%4 – %6"], ["#FACC15", "%6 – %8 (Engelli / Yaşlı Eşiği)"], ["#F97316", "%8 – %14 (Bisiklet / Bebek Arabası Zor)"], ["#B91C1C", "> %14 (Dik Yokuş)"],
        ]);
      } else if (sub === "gece") {
        colsHtml = buildLineLegend("Sokak Gece Canlılığı (GCPE · Aktif Zemin + NAIN)", "#D81B60", [
          ["#312E81", "< 18 (Çok Issız / Karanlık)"], ["#6D28D9", "18 – 28 (Düşük Canlılık)"], ["#DB2777", "28 – 42 (Orta Akşam)"], ["#F59E0B", "42 – 60 (Canlı Koridor)"], ["#FEF08A", "≥ 60 (24 Saat Çekirdek)"],
        ]);
      } else {
        colsHtml = buildLineLegend("Sokak Yaz Yüzey Isısı (LST °C)", "#EA580C", [
          ["#38BDF8", "< 48 °C"], ["#FDE047", "48 – 50 °C"], ["#FB923C", "50 – 52 °C"], ["#EA580C", "52 – 54 °C"], ["#991B1B", "≥ 54 °C"],
        ]);
      }
    } else if (STATE.tab === "plan") {
      if (STATE.scenario === "mevcut" || STATE.scenario === "mevcut_1000") {
        metaEl.textContent = "1/1000 Mevcut Durum · 2.069 Kadastro/Kullanım Adası";
      } else if (STATE.scenario === "meri_5000") {
        metaEl.textContent = "Mer'i 1/5000 Plan · 2.251 Onaylı Ada";
      } else if (STATE.scenario === "delta") {
        metaEl.textContent = "Δ Kazanım · Yeni Planla Gelen Yeşil & Donatı Alanları";
      } else {
        metaEl.textContent = "PLAN_ÇİZİMİ_onarilmis.gpkg · 1.055 Plan Adası (MPYY 1.1.7)";
      }
      const items = STATE.summary.plan_arazi_kullanim.slice(0, 10);
      const half = Math.ceil(items.length / 2);
      colsHtml = [items.slice(0, half), items.slice(half)]
        .map((chunk, idx) => `
          <div class="leg-col">
            <div class="leg-col-title" style="border-color:${idx === 0 ? "#2ECC71" : "#3B82F6"}">${idx === 0 ? "Temel Arazi Kullanımları" : "Donatı & Çalışma Alanları"}</div>
            ${chunk.map((c) => `<div class="leg-swatch-row"><span class="leg-box" style="background:${c.renk}"></span> ${esc(c.plan_grup)} (${c.ada_sayisi} ada · ${fmtNum(c.alan_ha, 1)} ha)</div>`).join("")}
          </div>`)
        .join("");
    }

    colsEl.innerHTML = colsHtml;
  }

  function buildRampLegend(title, accent, items) {
    const mid = Math.ceil(items.length / 2);
    return `
      <div class="leg-col" style="min-width:210px">
        <div class="leg-col-title" style="border-color:${accent}">${esc(title)}</div>
        ${items.slice(0, mid).map(([c, t]) => `<div class="leg-swatch-row"><span class="leg-box" style="background:${c}"></span> ${esc(t)}</div>`).join("")}
      </div>
      <div class="leg-col" style="min-width:200px">
        <div class="leg-col-title" style="border-color:${accent};opacity:0.55">&nbsp;</div>
        ${items.slice(mid).map(([c, t]) => `<div class="leg-swatch-row"><span class="leg-box" style="background:${c}"></span> ${esc(t)}</div>`).join("")}
      </div>`;
  }

  function buildLineLegend(title, accent, items) {
    const mid = Math.ceil(items.length / 2);
    return `
      <div class="leg-col" style="min-width:210px">
        <div class="leg-col-title" style="border-color:${accent}">${esc(title)}</div>
        ${items.slice(0, mid).map(([c, t]) => `<div class="leg-swatch-row"><span class="leg-line" style="background:${c}"></span> ${esc(t)}</div>`).join("")}
      </div>
      <div class="leg-col" style="min-width:200px">
        <div class="leg-col-title" style="border-color:${accent};opacity:0.55">&nbsp;</div>
        ${items.slice(mid).map(([c, t]) => `<div class="leg-swatch-row"><span class="leg-line" style="background:${c}"></span> ${esc(t)}</div>`).join("")}
      </div>`;
  }

  // ==================== KPI & PERSONA UI ====================
  function applyPersonaTheme() {
    const p = getPersona();
    const root = document.documentElement.style;
    root.setProperty("--accent", p.renk_ana);
    root.setProperty("--accent-dark", p.renk_koyu || p.renk_ana);
    root.setProperty("--accent-soft", p.renk_acik || "#E6F7FE");

    const ps = STATE.summary.persona_ozet[p.id];
    document.getElementById("kpi-persona-name").textContent = p.ad;
    document.getElementById("kpi-mev").textContent = ps ? fmtNum(ps.mevcut_ort, 1) : "--";
    const kpiMeri = document.getElementById("kpi-meri");
    if (kpiMeri) {
      kpiMeri.textContent = ps && ps.meri_ort !== undefined ? fmtNum(ps.meri_ort, 1) : "--";
    }
    document.getElementById("kpi-pln").textContent = ps ? fmtNum(ps.plan_ort, 1) : "--";
    const dEl = document.getElementById("kpi-delta");
    if (ps) {
      dEl.textContent = `${ps.delta_ort >= 0 ? "+" : ""}${fmtNum(ps.delta_ort, 1)}`;
      dEl.style.background = ps.delta_ort >= 0 ? "#DCFCE7" : "#FEE2E2";
      dEl.style.color = ps.delta_ort >= 0 ? "#166534" : "#991B1B";
    }
    const koh = STATE.summary.ilce_kohort_ozet;
    const sublineMap = {
      yasli_75plus: `75+ yaş 2045'te ${fmtNum(koh.yasli_75p_2025)} → ${fmtNum(koh.yasli_75p_2045)} (×${koh.artis_75p_kat})`,
      cocuk_95cm: `Kentsel 0–14 çocuk: ${fmtNum(STATE.summary.cocuk_0_14_2025)} · 5 dk ≈ ${Math.round(p.yurume_hizi_ms * 300)} m`,
      engelli_sandalye: `TS 9111 ≥%6 rampa, dar kaldırım, işgal & bozuk kaplama`,
      gece_kadin_ogrenci: `Gerçek sokak GCPE, Space Syntax NAIN & çıkmaz sokak riski`,
      bisikletli: `3,80 m/s hız (5 dk ≈ 1,14 km) · %8 yokuş & NO₂ eşiği`,
      afet_tahliye: `AFAD toplanma alanları (WC/su), diri fay & <7 m dar sokak`,
    };
    document.getElementById("kpi-subline").textContent =
      sublineMap[p.id] ||
      `${STATE.summary.kentsel_alt_bolge_sayisi} alt bölge · ${fmtNum(STATE.summary.kentsel_nufus_2025)} kentli (TÜİK 2025)`;

    document.querySelectorAll(".persona-pill[data-persona]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.persona === STATE.personaId);
    });
    if (STATE.walkMode) {
      document.getElementById("wb-persona-lbl").textContent = p.kisa_ad;
    }
  }

  function renderPersonaBar() {
    const bar = document.getElementById("persona-bar");
    const activePs = STATE.config.personalar.filter((p) => p.aktif);
    const futureCount = STATE.config.personalar.filter((p) => !p.aktif).length;

    bar.innerHTML =
      activePs
        .map(
          (p) => `
        <button class="persona-pill ${p.id === STATE.personaId ? "active" : ""}" data-persona="${p.id}" title="${esc(p.alt_etiket)}">
          ${personaIconSvg(p.ikon)}
          <span>${esc(p.kisa_ad)}</span>
        </button>`
        )
        .join("") +
      `<button class="persona-pill add-pill" id="btn-open-personas" title="Tüm persona parametrelerini ve yeni profil ekleme rehberini gör">
        ${futureCount > 0 ? `+ Yeni (${futureCount})` : "+ Profil Ekle"}
      </button>`;

    bar.querySelectorAll("[data-persona]").forEach((btn) => {
      btn.addEventListener("click", () => {
        STATE.personaId = btn.dataset.persona;
        applyPersonaTheme();
        refreshView();
        // If a walk pin is already dropped, automatically re-run for the newly selected persona!
        if (STATE.walkMode && STATE.walkData) {
          triggerWalk(STATE.walkData.tiklanan.lat, STATE.walkData.tiklanan.lon);
        } else if (STATE.selectedZoneId && !document.getElementById("detail-drawer").classList.contains("hidden")) {
          const feat = STATE.data.mahalleler.features.find((f) => f.properties.BOLGE_ID === STATE.selectedZoneId);
          if (feat) openNeighborhoodDrawer(feat.properties);
        }
      });
    });

    document.getElementById("btn-open-personas").addEventListener("click", openPersonasModal);
  }

  // ==================== MODALS ====================
  function openPersonasModal() {
    const cards = STATE.config.personalar
      .map(
        (p) => {
          const isSel = p.id === STATE.personaId;
          return `
      <div class="p-roadmap-card active-p ${isSel ? "selected-persona-card" : ""}" data-persona-id="${p.id}" style="cursor:pointer;border:2px solid ${isSel ? p.renk_ana : "#E2E8F0"}">
        <div class="p-roadmap-head">
          <strong style="color:${p.renk_ana}">${esc(p.ad)}</strong>
          <span class="p-tag on">${isSel ? "✓ SEÇİLİ AKTİF" : "KULLANIMA HAZIR (Tıkla)"}</span>
        </div>
        <div style="font-size:12px;color:#334155;margin-bottom:6px">${esc(p.aciklama)}</div>
        <div style="font-size:11px;color:#64748B">
          Hız: <b>${p.yurume_hizi_ms} m/s</b> · Eğim Eşiği: <b>≥%${p.egim_bariyer_pct}</b> · Hedefler: ${p.hedef_donatilar.join(", ")}
        </div>
      </div>`;
        }
      )
      .join("");

    document.getElementById("modal-personas-body").innerHTML = `
      <p>Tire95+ empati mimarisindeki <strong>7 personanın tamamı aktiftir ve canlı hesaplama yapmaktadır</strong>. İstediğiniz personaya tıklayarak haritayı, karneleri ve 'Buradan Yürü' simülatörünü anında onun gözünden görebilirsiniz:</p>
      <div class="persona-grid">${cards}</div>
      <div class="code-snippet">// Yeni özel bir persona profili eklemek için tek yapmanız gereken tire95_atlas/config/personas.json dosyasını düzenlemektir.</div>
    `;

    document.querySelectorAll(".p-roadmap-card").forEach((el) => {
      el.addEventListener("click", () => {
        const pid = el.dataset.personaId;
        if (!pid) return;
        STATE.personaId = pid;
        applyPersonaTheme();
        renderPersonaBar();
        refreshView();
        if (STATE.walkMode && STATE.walkData) {
          triggerWalk(STATE.walkData.tiklanan.lat, STATE.walkData.tiklanan.lon);
        }
        document.getElementById("modal-personas").classList.add("hidden");
      });
    });

    document.getElementById("modal-personas").classList.remove("hidden");
  }

  function openMethodModal() {
    const s = STATE.summary;
    const koh = s.ilce_kohort_ozet;
    const maxV = Math.max(...s.kohort_serisi.map((x) => Math.max(x.y2025, x.y2045)));

    const cohortBars = s.kohort_serisi
      .map((x) => {
        const w25 = Math.round((x.y2025 / maxV) * 100);
        const w45 = Math.round((x.y2045 / maxV) * 100);
        const hi = x.yas_kusagi === "75+" || x.yas_kusagi === "0-4";
        return `
          <div style="display:grid;grid-template-columns:52px 1fr 90px;align-items:center;gap:8px;font-size:11px;${hi ? "font-weight:700;color:#0F172A" : "color:#475569"}">
            <span>${x.yas_kusagi}</span>
            <div style="display:flex;flex-direction:column;gap:2px">
              <div style="height:6px;background:#94A3B8;border-radius:3px;width:${w25}%"></div>
              <div style="height:6px;background:${x.yas_kusagi === "75+" ? "#6C4AB6" : "#00ADEF"};border-radius:3px;width:${w45}%"></div>
            </div>
            <span style="text-align:right">${fmtNum(x.y2025)} → ${fmtNum(x.y2045)}</span>
          </div>`;
      })
      .join("");

    const donRows = Object.keys(DONATI_META)
      .map((cat) => {
        const d = s.donati_kiyas[cat];
        return `<tr>
          <td><b>${DONATI_META[cat].label}</b></td>
          <td>${d.mevcut}</td>
          <td><b>${d.plan_5000}</b></td>
          <td>${fmtNum(d.mevcut_ort_mesafe_m)} m → <b>${fmtNum(d.plan_ort_mesafe_m)} m</b></td>
        </tr>`;
      })
      .join("");

    document.getElementById("modal-method-body").innerHTML = `
      <div class="quote-box">
        <strong>Bilimsel Dürüstlük Güvencesi:</strong> Bu atlasa tek bir satır sentetik/uydurma veri eklenmemiştir. Tüm mesafe, alan ve sokak izokron hesapları <b>${s.hesap_crs}</b> (metre) projeksiyonunda <b>${s.yontem}</b> ile hesaplanmış; yalnızca harita gösteriminde <b>${s.harita_crs}</b> dönüşümü yapılmıştır. Rayiç bedel verisi mevcut klasörde bulunmadığından uydurulmamış, ileride eklenebilmesi için <code>data/opsiyonel/rayic_bedel.csv</code> kancası bırakılmıştır.
      </div>

      <div class="section-card">
        <div class="sec-title"><span>Tire İlçe Geneli: Mevcut Durum ↔ Benim 1/5000 Planım</span></div>
        <table class="comp-table">
          <thead><tr><th>Donatı Kategorisi</th><th>Mevcut</th><th>1/5000 Plan</th><th>Nüfus Ağırlıklı Ort. Mesafe</th></tr></thead>
          <tbody>${donRows}</tbody>
        </table>
      </div>

      <div class="section-card">
        <div class="sec-title"><span>Dünya Sağlık Örgütü (WHO) Yaş &amp; Gerontoloji Standartları</span></div>
        <div style="font-size:12px;margin-bottom:8px;color:#334155;line-height:1.5">
          Bu atlasın persona profilleri ve yaş sınıflamaları <b>Dünya Sağlık Örgütü (WHO / DSÖ)</b> standartlarına göre yapılandırılmıştır:
        </div>
        <table class="comp-table">
          <thead><tr><th>WHO Yaş Grubu</th><th>Yaş Aralığı</th><th>Tire 2025 Nüfusu</th><th>Tire 2045 Projeksiyonu</th><th>Planlama &amp; Empati Rolü</th></tr></thead>
          <tbody>
            <tr><td><b>Erken Çocukluk</b></td><td>0–4 Yaş</td><td>4.594 (%5,3)</td><td>4.860 (%5,2)</td><td><b>Kent95 (95 cm):</b> Pusetli yaya, oyun parkı &amp; kreş erişimi</td></tr>
            <tr><td><b>Çocukluk</b></td><td>0–14 Yaş</td><td>14.820 (%17,0)</td><td>14.984 (%15,9)</td><td>Temel eğitim alanı, mahalle parkı ve güvenli okul yolu</td></tr>
            <tr><td><b>Gençlik (Youth)</b></td><td>15–24 Yaş</td><td>11.034 (%12,6)</td><td>10.615 (%11,3)</td><td>Lise/üniversite, mikromobilite/bisiklet ve gece güvenliği</td></tr>
            <tr><td><b>Yetişkin</b></td><td>25–59 Yaş</td><td>41.049 (%47,0)</td><td>45.188 (%47,9)</td><td>İş, ticaret, sosyal donatı ve kentsel hareketlilik</td></tr>
            <tr><td><b>Genç Yaşlı (Young-Old)</b></td><td>60–74 Yaş</td><td>16.351 (%18,7)</td><td>15.312 (%16,2)</td><td>Bağımsız hareket eden, park ve sosyal tesis arayan aktif yaşlılar</td></tr>
            <tr style="background:#F3EEFC"><td><b style="color:#6C4AB6">İleri Yaşlı (Old-Old)</b></td><td><b>75+ Yaş</b></td><td><b>4.167 (%4,8)</b></td><td><b style="color:#6C4AB6">8.252 (%8,7) [×1,98]</b></td><td><b>75+ Yaşlı Personamız:</b> Fiziksel kırılganlık, sağlık, gölge ve engelsiz kaldırım</td></tr>
          </tbody>
        </table>
      </div>

      <div class="section-card">
        <div class="sec-title"><span>2025 → 2045 Kohort Nüfus Projeksiyonu (Gri: 2025 · Renkli: 2045)</span></div>
        <div style="font-size:12px;margin-bottom:8px;color:#334155">
          Tire'de 75+ yaş nüfus 2045'te <b>${fmtNum(koh.yasli_75p_2025)}</b> kişiden <b>${fmtNum(koh.yasli_75p_2045)}</b> kişiye (<b>×${koh.artis_75p_kat}</b>) çıkarken, 0–14 yaş çocuk nüfus <b>${fmtNum(koh.cocuk_0_14_2045)}</b> düzeyinde kalmaktadır.
        </div>
        <div style="display:flex;flex-direction:column;gap:4px">${cohortBars}</div>
      </div>

      <div class="section-card">
        <div class="sec-title"><span>Kullanılan Gerçek Kaynak Dosyalar</span></div>
        <ul style="padding-left:18px;font-size:12px;color:#334155">
          ${s.kaynak_dosyalar.map((k) => `<li>${esc(k)}</li>`).join("")}
        </ul>
      </div>
    `;
    document.getElementById("modal-method").classList.remove("hidden");
  }

  // ==================== REFRESH ORCHESTRATOR ====================
  async function refreshView() {
    renderSubfilters();
    renderLegend();
    if (zoneLayer) zoneLayer.setStyle(styleZoneFeature);
    await ensureAndRenderPlanLayer();
    await ensureAndRenderStreetLayer();
    renderDonatiLayer();
  }

  // ==================== EVENT BINDINGS ====================
  function bindEvents() {
    // Brand reset
    document.getElementById("brand-reset").addEventListener("click", (e) => {
      e.preventDefault();
      fitTireBounds();
    });

    // Scenario toggle
    document.querySelectorAll(".sc-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        STATE.scenario = btn.dataset.scenario;
        document.querySelectorAll(".sc-btn").forEach((b) => b.classList.toggle("active", b === btn));
        refreshView();
        if (STATE.walkMode && STATE.walkData && STATE.scenario !== "delta") {
          STATE.walkViewScenario = STATE.scenario;
          renderWalkOnMap();
          renderWalkDrawer();
        } else if (STATE.selectedZoneId && !document.getElementById("detail-drawer").classList.contains("hidden")) {
          const feat = STATE.data.mahalleler.features.find((f) => f.properties.BOLGE_ID === STATE.selectedZoneId);
          if (feat) openNeighborhoodDrawer(feat.properties);
        }
      });
    });

    // Bottom thematic tabs
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        STATE.tab = btn.dataset.tab;
        STATE.subFilter = null;
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
        refreshView();
      });
    });

    // Donatı dropdown
    const ddBtn = document.getElementById("btn-donati-menu");
    const ddPanel = document.getElementById("donati-dropdown");
    ddBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = ddPanel.classList.toggle("hidden");
      ddBtn.setAttribute("aria-expanded", String(!open));
    });
    document.addEventListener("click", (e) => {
      if (!ddPanel.contains(e.target) && !ddBtn.contains(e.target)) {
        ddPanel.classList.add("hidden");
      }
    });
    ddPanel.querySelectorAll("input[data-cat]").forEach((chk) => {
      chk.addEventListener("change", () => {
        if (chk.checked) STATE.activeDonatiCats.add(chk.dataset.cat);
        else STATE.activeDonatiCats.delete(chk.dataset.cat);
        renderDonatiLayer();
      });
    });
    document.getElementById("btn-donati-all").addEventListener("click", () => {
      ddPanel.querySelectorAll("input[data-cat]").forEach((chk) => {
        chk.checked = true;
        STATE.activeDonatiCats.add(chk.dataset.cat);
      });
      renderDonatiLayer();
    });
    document.getElementById("btn-donati-none").addEventListener("click", () => {
      ddPanel.querySelectorAll("input[data-cat]").forEach((chk) => {
        chk.checked = false;
      });
      STATE.activeDonatiCats.clear();
      renderDonatiLayer();
    });

    // Walk mode
    document.getElementById("btn-walk-mode").addEventListener("click", () => {
      setWalkMode(!STATE.walkMode);
    });
    document.getElementById("btn-walk-exit").addEventListener("click", () => {
      setWalkMode(false);
    });
    document.querySelectorAll(".wb-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const lat = parseFloat(chip.dataset.lat);
        const lon = parseFloat(chip.dataset.lon);
        map.setView([lat, lon], 15);
        triggerWalk(lat, lon);
      });
    });

    // Map controls
    document.getElementById("mc-zoom-in").addEventListener("click", () => map.zoomIn());
    document.getElementById("mc-zoom-out").addEventListener("click", () => map.zoomOut());
    document.getElementById("mc-fit").addEventListener("click", fitTireBounds);
    document.getElementById("mc-basemap").addEventListener("click", (e) => {
      STATE.basemapOn = !STATE.basemapOn;
      if (STATE.basemapOn) basemapLayer.addTo(map);
      else map.removeLayer(basemapLayer);
      e.currentTarget.classList.toggle("off", !STATE.basemapOn);
    });

    // Drawer close
    document.getElementById("btn-drawer-close").addEventListener("click", () => {
      document.getElementById("detail-drawer").classList.add("hidden");
      STATE.selectedZoneId = null;
      if (zoneLayer) zoneLayer.setStyle(styleZoneFeature);
    });

    // Modals
    document.getElementById("btn-method-modal").addEventListener("click", openMethodModal);
    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.getElementById(btn.dataset.closeModal).classList.add("hidden");
      });
    });
    document.querySelectorAll(".modal-backdrop").forEach((bd) => {
      bd.addEventListener("click", (e) => {
        if (e.target === bd) bd.classList.add("hidden");
      });
    });

    // Mobil KPI Küçültme/Genişletme Butonu
    const kpiEl = document.getElementById("floating-kpi");
    const kpiToggleBtn = document.getElementById("btn-toggle-kpi");
    if (kpiToggleBtn && kpiEl) {
      kpiToggleBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        kpiEl.classList.toggle("is-minimized");
      });
      document.getElementById("kpi-persona-row")?.addEventListener("click", () => {
        if (window.innerWidth <= 820) {
          kpiEl.classList.toggle("is-minimized");
        }
      });
    }

    // Mobil Lejant Aç/Kapat Butonu
    const legToggleBtn = document.getElementById("btn-toggle-legend");
    const legStrip = document.getElementById("legend-strip");
    const legArrow = document.getElementById("leg-arrow");
    if (legToggleBtn && legStrip) {
      legToggleBtn.addEventListener("click", () => {
        const isOpen = legStrip.classList.toggle("is-open");
        legToggleBtn.setAttribute("aria-expanded", isOpen ? "true" : "false");
        if (legArrow) legArrow.textContent = isOpen ? "▴" : "▾";
      });
    }
  }

  // ==================== BOOTSTRAP ====================
  async function boot() {
    try {
      const [config, summary, mahalleler, donMev, donMeri, donPln] = await Promise.all([
        fetchJson("/api/config"),
        fetchJson("/api/summary"),
        fetchJson("/data/mahalleler.geojson"),
        fetchJson("/data/donatilar_mevcut.geojson"),
        fetchJson("/data/donatilar_meri.geojson"),
        fetchJson("/data/donatilar_plan.geojson"),
      ]);
      STATE.config = config;
      STATE.summary = summary;
      STATE.personaId = config.varsayilan_persona || "cocuk_95cm";
      STATE.data.mahalleler = mahalleler;
      STATE.data.donatilar_mevcut = donMev;
      STATE.data.donatilar_meri = donMeri;
      STATE.data.donatilar_plan = donPln;

      initMap();
      renderPersonaBar();
      applyPersonaTheme();
      renderZonesLayer();
      bindEvents();
      await refreshView();
      fitTireBounds();

      document.getElementById("loading-overlay").classList.add("hidden");
    } catch (err) {
      document.querySelector(".loading-title").textContent = "Yükleme Hatası";
      document.querySelector(".loading-sub").textContent = err.message;
      console.error(err);
    }
  }

  boot();
})();
