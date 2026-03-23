"""
Comment Scraper — Streamlit arayüzü.
Çalıştırma: streamlit run ui.py
"""

from __future__ import annotations

import time
from collections import deque
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
import yaml

from main import load_config, load_keywords, run_pipeline

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.yaml"
KEYWORDS_PATH = ROOT / "keywords.csv"
EXAMPLE_CONFIG = ROOT / "config.example.yaml"
EXAMPLE_KEYWORDS = ROOT / "keywords.example.csv"
OUTPUT_CSV = ROOT / "output" / "matched_reviews.csv"


def _play_date_window_progress(
    date_from: date, date_to: date, oldest_kept: date | None
) -> tuple[float, str]:
    """Çubuk, takvim aralığında en eski toplanan tarihe göre ne kadar geriye gidildiğini gösterir."""
    if oldest_kept is None:
        return (
            0.0,
            "Aralığa giren ilk yorum bekleniyor (gelen partiler daha yeni olabilir).",
        )
    if date_from > date_to:
        return 0.0, "Tarih aralığı geçersiz."
    span_days = (date_to - date_from).days
    if span_days <= 0:
        return (
            1.0,
            f"Tek günlük aralık; en eski toplanan: **{oldest_kept.isoformat()}**",
        )
    depth = (date_to - oldest_kept).days
    p = max(0.0, min(1.0, depth / span_days))
    left_days = max(0, (oldest_kept - date_from).days)
    return (
        p,
        f"Takvim taraması **~{100 * p:.0f}%** · En eski: **{oldest_kept.isoformat()}** · "
        f"Başlangıca kalan **~{left_days}** gün.",
    )


def _default_cfg() -> dict[str, Any]:
    return {
        "keywords_file": "keywords.csv",
        "date_from": "2025-01-01",
        "date_to": date.today().strftime("%Y-%m-%d"),
        "date_to_mode": "today",
        "ios_countries": ["us"],
        "android_locales": [{"lang": "en", "country": "us"}],
        "apps": [
            {
                "name": "Örnek Uygulama",
                "android_package": "com.example.app",
                "ios_app_id": 284815942,
            }
        ],
    }


def _load_cfg_file() -> dict[str, Any]:
    if CONFIG_PATH.exists():
        return load_config(CONFIG_PATH)
    if EXAMPLE_CONFIG.exists():
        cfg = load_config(EXAMPLE_CONFIG)
        cfg["keywords_file"] = "keywords.csv"
        return cfg
    return _default_cfg()


def _load_keywords_list() -> list[str]:
    if KEYWORDS_PATH.exists():
        return load_keywords(KEYWORDS_PATH)
    if EXAMPLE_KEYWORDS.exists():
        return load_keywords(EXAMPLE_KEYWORDS)
    return ["crash", "slow"]


def _apps_to_df(apps: list[dict[str, Any]] | None) -> pd.DataFrame:
    rows = apps or []
    if not rows:
        rows = [{"name": "", "android_package": "", "ios_app_id": None}]
    rec: list[dict[str, Any]] = []
    for a in rows:
        ios = a.get("ios_app_id")
        if ios is not None:
            try:
                ios = int(ios)
            except (TypeError, ValueError):
                ios = None
        rec.append(
            {
                "name": str(a.get("name", "") or ""),
                "android_package": str(a.get("android_package", "") or ""),
                "ios_app_id": ios,
            }
        )
    return pd.DataFrame(rec)


def _df_to_apps(df: pd.DataFrame) -> list[dict[str, Any]]:
    apps: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        name = str(row.get("name", "") or "").strip()
        pkg = str(row.get("android_package", "") or "").strip()
        ios = row.get("ios_app_id")
        if pd.isna(ios) or ios is None or str(ios).strip() == "":
            ios_out = None
        else:
            try:
                ios_out = int(float(ios))
            except (ValueError, TypeError):
                ios_out = None
        if not name and not pkg and ios_out is None:
            continue
        display = name or pkg or (str(ios_out) if ios_out is not None else "Uygulama")
        apps.append(
            {
                "name": display,
                "android_package": pkg or None,
                "ios_app_id": ios_out,
            }
        )
    return apps


def _keywords_to_df(kws: list[str]) -> pd.DataFrame:
    if not kws:
        return pd.DataFrame({"keyword": [""]})
    return pd.DataFrame({"keyword": kws})


def _df_to_keywords(df: pd.DataFrame) -> list[str]:
    if df is None or df.empty or "keyword" not in df.columns:
        return []
    out: list[str] = []
    for x in df["keyword"].tolist():
        if pd.isna(x):
            continue
        s = str(x).strip()
        if s and s.lower() != "nan":
            out.append(s)
    return out


def _save_keywords_csv(path: Path, keywords: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    import csv

    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["keyword"])
        for k in keywords:
            w.writerow([k])


def _save_config_yaml(path: Path, cfg: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        yaml.dump(
            cfg,
            f,
            allow_unicode=True,
            default_flow_style=False,
            sort_keys=False,
            Dumper=yaml.SafeDumper,
        )


def _parse_date_widget(v: Any) -> str:
    if isinstance(v, datetime):
        return v.date().strftime("%Y-%m-%d")
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d")
    s = str(v).strip()
    return s[:10] if len(s) >= 10 else date.today().strftime("%Y-%m-%d")


def _safe_date_value(s: str) -> date:
    try:
        return date.fromisoformat(s[:10])
    except (ValueError, TypeError):
        return date.today()


def _ios_df_from_cfg(cfg: dict[str, Any]) -> pd.DataFrame:
    raw = cfg.get("ios_countries")
    if isinstance(raw, list) and raw:
        rows = [str(x).strip() for x in raw if str(x).strip()]
        if rows:
            return pd.DataFrame({"country": rows})
    c = str(cfg.get("ios_country", "us") or "us").strip()
    return pd.DataFrame({"country": [c]})


def _android_df_from_cfg(cfg: dict[str, Any]) -> pd.DataFrame:
    raw = cfg.get("android_locales")
    if isinstance(raw, list) and raw:
        langs: list[str] = []
        countries: list[str] = []
        for item in raw:
            if isinstance(item, dict):
                la = str(item.get("lang", "")).strip()
                co = str(item.get("country", "")).strip()
                if la and co:
                    langs.append(la)
                    countries.append(co)
        if langs:
            return pd.DataFrame({"lang": langs, "country": countries})
    return pd.DataFrame(
        [
            {
                "lang": str(cfg.get("android_lang", "en")),
                "country": str(cfg.get("android_country", "us")),
            }
        ]
    )


def _df_to_ios_countries(df: pd.DataFrame) -> list[str]:
    if df is None or df.empty or "country" not in df.columns:
        return ["us"]
    out: list[str] = []
    for x in df["country"].tolist():
        if pd.isna(x):
            continue
        s = str(x).strip().lower()
        if s:
            out.append(s)
    return out or ["us"]


def _df_to_android_locales(df: pd.DataFrame) -> list[dict[str, str]]:
    if df is None or df.empty:
        return [{"lang": "en", "country": "us"}]
    out: list[dict[str, str]] = []
    for _, row in df.iterrows():
        lang = str(row.get("lang", "") or "").strip().lower()
        country = str(row.get("country", "") or "").strip().lower()
        if lang and country:
            out.append({"lang": lang, "country": country})
    return out or [{"lang": "en", "country": "us"}]


def main() -> None:
    st.set_page_config(page_title="Comment Scraper", layout="wide")
    st.title("Comment Scraper")
    st.caption("Uygulama listesi ve anahtar kelimeleri düzenleyin; tarih aralığı seçip çalıştırın.")

    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))

    if "initialized" not in st.session_state:
        cfg0 = _load_cfg_file()
        st.session_state.cfg = cfg0
        st.session_state.apps_df = _apps_to_df(cfg0.get("apps"))
        st.session_state.kw_df = _keywords_to_df(_load_keywords_list())
        st.session_state.date_from = _parse_date_widget(cfg0.get("date_from"))
        st.session_state.date_to = _parse_date_widget(cfg0.get("date_to"))
        st.session_state.end_date_is_today = cfg0.get("date_to_mode", "today") != "fixed"
        st.session_state.ios_countries_df = _ios_df_from_cfg(cfg0)
        st.session_state.android_locales_df = _android_df_from_cfg(cfg0)
        st.session_state.initialized = True

    if "end_date_is_today" not in st.session_state:
        st.session_state.end_date_is_today = True

    col_l, col_r = st.columns(2, gap="large")

    with col_l:
        st.subheader("Uygulamalar")
        st.caption("Android: paket adı · iOS: App Store sayısal id (boş bırakılabilir).")
        apps_edited = st.data_editor(
            st.session_state.apps_df,
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "name": st.column_config.TextColumn("Ad", width="medium"),
                "android_package": st.column_config.TextColumn("Android paket", width="large"),
                "ios_app_id": st.column_config.NumberColumn(
                    "iOS App ID",
                    width="small",
                    format="%d",
                    step=1,
                ),
            },
            key="apps_editor",
        )

    with col_r:
        st.subheader("Anahtar kelimeler")
        st.caption("Yorum metninde geçen (büyük/küçük harf duyarsız) kelimeler eşleşir.")
        kw_edited = st.data_editor(
            st.session_state.kw_df,
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "keyword": st.column_config.TextColumn("Kelime", width="large"),
            },
            key="kw_editor",
        )

    st.subheader("Tarih ve mağaza")
    st.info(
        "Hızlı atlama yok: Google Play ve App Store halka açık uçlarında “şu tarihler arası” "
        "diye doğrudan sorgu yok; yorumlar çoğunlukla **en yeniden eskiye** gelir. Aralığın dışı "
        "kalanlar atlanır; çok yorumlu uygulamalarda eski günlere inmek uzun sürebilir."
    )
    c1, c2 = st.columns(2)
    with c1:
        d_from = st.date_input(
            "Başlangıç",
            value=_safe_date_value(st.session_state.date_from),
            key="d_from",
            help="Dâhil: seçtiğin günün başlangıcı (takvim günü).",
        )
    with c2:
        end_today = st.checkbox(
            "Bitiş: her zaman bugün (önerilen)",
            key="end_date_is_today",
            help="Açıkken bitiş tarihi otomatik bugün olur; en güncel yorumlar aralığa girer.",
        )
        if end_today:
            d_to = date.today()
            st.caption(f"Bitiş otomatik: **{d_to.isoformat()}** (her açılışta güncel)")
        else:
            d_to = st.date_input(
                "Bitiş (manuel)",
                value=_safe_date_value(st.session_state.date_to),
                key="d_to_manual",
            )
    st.caption("Aralık: başlangıç ve bitiş günleri **dâhil** (takvim günü).")

    with st.expander("Mağaza bölgeleri (çoklu — sırayla çekilir)", expanded=False):
        st.caption(
            "Her satır sırayla kullanılır. Birden fazla ülke/dil = daha fazla yorum; "
            "aynı yorum farklı bölgede tekrar ederse CSV’de tek satır (yinelenen atlanır). "
            "Ülke kodları: us, tr, gb, de …"
        )
        ios_edited = st.data_editor(
            st.session_state.ios_countries_df,
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "country": st.column_config.TextColumn(
                    "App Store ülke",
                    help="Örn: us, tr, gb",
                ),
            },
            key="ios_countries_editor",
        )
        st.caption("Google Play — her satır dil + ülke (ör. en+us, tr+tr)")
        android_edited = st.data_editor(
            st.session_state.android_locales_df,
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "lang": st.column_config.TextColumn("Play dil", help="en, tr, de …"),
                "country": st.column_config.TextColumn("Play ülke", help="us, tr, de …"),
            },
            key="android_locales_editor",
        )

    b1, b2, _ = st.columns([1, 1, 2])
    with b1:
        save_clicked = st.button("Kaydet (config + keywords.csv)", type="secondary", use_container_width=True)
    with b2:
        run_clicked = st.button("Yorumları çek ve CSV üret", type="primary", use_container_width=True)

    apps_df = pd.DataFrame(apps_edited) if apps_edited is not None else st.session_state.apps_df
    kw_df = pd.DataFrame(kw_edited) if kw_edited is not None else st.session_state.kw_df
    ios_df = pd.DataFrame(ios_edited) if ios_edited is not None else st.session_state.ios_countries_df
    android_df = pd.DataFrame(android_edited) if android_edited is not None else st.session_state.android_locales_df

    if save_clicked:
        apps_list = _df_to_apps(apps_df)
        kws = _df_to_keywords(kw_df)
        if not apps_list:
            st.error("En az bir uygulama satırı (ad veya paket veya iOS id) girin.")
        elif not kws:
            st.error("En az bir anahtar kelime girin.")
        else:
            d_to_save = date.today() if st.session_state.end_date_is_today else d_to
            ios_list = _df_to_ios_countries(ios_df)
            android_locales = _df_to_android_locales(android_df)
            cfg_out: dict[str, Any] = {
                "keywords_file": "keywords.csv",
                "date_from": _parse_date_widget(d_from),
                "date_to": _parse_date_widget(d_to_save),
                "date_to_mode": "today" if st.session_state.end_date_is_today else "fixed",
                "ios_countries": ios_list,
                "android_locales": android_locales,
                "apps": apps_list,
            }
            _save_config_yaml(CONFIG_PATH, cfg_out)
            _save_keywords_csv(KEYWORDS_PATH, kws)
            st.session_state.apps_df = _apps_to_df(apps_list)
            st.session_state.kw_df = _keywords_to_df(kws)
            st.session_state.date_from = cfg_out["date_from"]
            st.session_state.date_to = cfg_out["date_to"]
            st.session_state.end_date_is_today = cfg_out["date_to_mode"] == "today"
            st.session_state.ios_countries_df = pd.DataFrame({"country": ios_list})
            st.session_state.android_locales_df = pd.DataFrame(
                [{"lang": x["lang"], "country": x["country"]} for x in android_locales]
            )
            st.session_state.flash = f"Kaydedildi: {CONFIG_PATH.name}, {KEYWORDS_PATH.name}"
            st.rerun()

    if run_clicked:
        apps_list = _df_to_apps(apps_df)
        kws = _df_to_keywords(kw_df)
        if not apps_list:
            st.error("En az bir uygulama satırı girin.")
        elif not kws:
            st.error("En az bir anahtar kelime girin.")
        elif d_from > d_to:
            st.error("Başlangıç tarihi bitişten sonra olamaz.")
        else:
            d_to_run = date.today() if st.session_state.end_date_is_today else d_to
            ios_list = _df_to_ios_countries(ios_df)
            android_locales = _df_to_android_locales(android_df)
            cfg_run = {
                "date_from": _parse_date_widget(d_from),
                "date_to": _parse_date_widget(d_to_run),
                "ios_countries": ios_list,
                "android_locales": android_locales,
                "apps": apps_list,
            }
            log_lines: deque[str] = deque(maxlen=500)

            prog = st.progress(0.0)
            prog_cap = st.empty()

            def _on_play_batch(
                total: int,
                page: int,
                added: int,
                oldest_kept: date | None,
                region: str,
            ) -> None:
                p, tinfo = _play_date_window_progress(d_from, d_to_run, oldest_kept)
                prog.progress(p)
                reg = f" [{region}]" if region else ""
                prog_cap.caption(
                    f"Play{reg}: **{total:,}** yorum · Parti **{page}** · Son parti **+{added}** · {tinfo}"
                )

            with st.status("Yorumlar çekiliyor…", expanded=True) as status:
                status.write(
                    "**Durum:** Play çubuğu, seçtiğiniz **takvim aralığında** şu ana kadar en eski "
                    "hangi güne kadar geri gidildiğine göre hesaplanır."
                )
                live_log = st.empty()

                def _log(msg: str) -> None:
                    log_lines.append(msg)
                    tail = "\n".join(log_lines)
                    live_log.text(tail[-12000:] if len(tail) > 12000 else tail)

                try:
                    n = run_pipeline(
                        cfg_run,
                        kws,
                        OUTPUT_CSV,
                        log=_log,
                        play_batch_callback=_on_play_batch,
                        play_batch_log_every=40,
                    )
                    prog.progress(1.0)
                    prog_cap.caption("Çekme tamamlandı.")
                    status.update(label=f"Tamam — {n} eşleşen satır", state="complete")
                except Exception as e:
                    status.update(label="Hata", state="error")
                    st.exception(e)
                    if log_lines:
                        with st.expander("Hata anına kadar günlük"):
                            st.code("\n".join(log_lines), language=None)
                    return

            if log_lines:
                with st.expander("Tam işlem günlüğü", expanded=False):
                    st.code("\n".join(log_lines), language=None)

            st.success(f"{n} satır yazıldı: `{OUTPUT_CSV}`")
            data = OUTPUT_CSV.read_bytes()
            st.download_button(
                label="CSV indir",
                data=data,
                file_name=OUTPUT_CSV.name,
                mime="text/csv",
                type="primary",
            )


if __name__ == "__main__":
    main()
