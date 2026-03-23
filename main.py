"""
Play Store + App Store yorumlarını çeker; keyword ve tarih aralığına göre süzer.
Keyword listesi ve uygulama tanımları config + csv/xlsx üzerinden değiştirilebilir.

Sınırlamalar:
- App Store halka RSS ile yaklaşık son 500 yorum (sayfalama üst sınırı).
- Mağaza ToS ve rate limit: makul gecikmeler kullanın; yoğun scraping risklidir.
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, TextIO

import requests
import yaml
from dateutil import parser as dateparser
from google_play_scraper import Sort, reviews as gp_reviews

try:
    import pandas as pd
except ImportError:
    pd = None  # type: ignore

try:
    import ahocorasick  # type: ignore
except ImportError:
    ahocorasick = None  # type: ignore


@dataclass
class AppTarget:
    name: str
    android_package: str | None
    ios_app_id: int | None


def load_config(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_keywords(path: Path) -> list[str]:
    suf = path.suffix.lower()
    if suf == ".csv":
        rows: list[str] = []
        with path.open(encoding="utf-8-sig", newline="") as f:
            r = csv.DictReader(f)
            if not r.fieldnames:
                return []
            key_col = r.fieldnames[0]
            for row in r:
                v = (row.get(key_col) or "").strip()
                if v:
                    rows.append(v)
        return rows
    if suf in (".xlsx", ".xlsm", ".xls"):
        if pd is None:
            raise RuntimeError("xlsx için pandas + openpyxl gerekli: pip install pandas openpyxl")
        df = pd.read_excel(path, dtype=str)
        if df.empty:
            return []
        col = df.columns[0]
        return [str(x).strip() for x in df[col].tolist() if str(x).strip() and str(x).lower() != "nan"]
    raise ValueError(f"Desteklenmeyen keyword dosyası: {path}")


def parse_day(s: str) -> date:
    return datetime.strptime(s.strip(), "%Y-%m-%d").date()


def day_start(d: date) -> datetime:
    return datetime(d.year, d.month, d.day)


def day_end(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 23, 59, 59, 999999)


def _review_calendar_date(at: Any) -> date | None:
    """Play/App Store tarihini takvim gününe indirger (saat dilimi karışıklığı azalır)."""
    if at is None:
        return None
    if isinstance(at, datetime):
        return at.date()
    if isinstance(at, date):
        return at
    return None


def _truncate_for_log(text: str, max_len: int = 180) -> str:
    if not text or not str(text).strip():
        return "(boş metin)"
    t = " ".join(str(text).split())
    if len(t) <= max_len:
        return t
    return t[: max_len - 1] + "…"


class KeywordMatcher:
    """
    Çok kelimeli içerir (substring) araması.
    - Varsayılan: Aho–Corasick — metin uzunluğunda tek geçiş, çok kelimede ölçeklenir.
    - pyahocorasick yoksa: kelimeler önceden küçük harfe alınır, yine de kelime sayısı × metin maliyeti.
    """

    __slots__ = ("_order", "_uniq", "_ac", "_kw_lower")

    def __init__(self, keywords: list[str]) -> None:
        self._order: dict[str, int] = {}
        uniq: list[str] = []
        seen_lower: set[str] = set()
        for i, raw in enumerate(keywords):
            k = str(raw).strip()
            if not k:
                continue
            kl = k.lower()
            if kl in seen_lower:
                continue
            seen_lower.add(kl)
            self._order[k] = i
            uniq.append(k)

        self._uniq = uniq
        self._ac = None
        self._kw_lower: list[tuple[str, str]] = []

        if not uniq:
            return

        if ahocorasick is not None:
            try:
                A = ahocorasick.Automaton()
                for kw in uniq:
                    A.add_word(kw.lower(), kw)
                A.make_automaton()
                self._ac = A
            except Exception:
                self._kw_lower = [(k, k.lower()) for k in uniq]
        else:
            self._kw_lower = [(k, k.lower()) for k in uniq]

    def match(self, text: str) -> list[str]:
        if not text or not self._uniq:
            return []
        if self._ac is not None:
            tl = text.lower()
            found: set[str] = set()
            for _end, orig_kw in self._ac.iter(tl):
                found.add(orig_kw)
            return sorted(found, key=lambda x: self._order[x])
        tl = text.lower()
        return [k for k, kl in self._kw_lower if kl in tl]

    def engine_label(self) -> str:
        if self._ac is not None:
            return "Aho–Corasick"
        return "doğrusal (pyahocorasick yok)"


def match_keywords(text: str, keywords: list[str]) -> list[str]:
    """Tek seferlik kullanım; döngüde KeywordMatcher oluşturup tekrar kullanın."""
    return KeywordMatcher(keywords).match(text)


def fetch_android_reviews(
    package: str,
    lang: str,
    country: str,
    date_from: date,
    date_to: date,
    pause_sec: float = 0.4,
    log: Callable[[str], None] | None = None,
    on_batch: Callable[[int, int, int, date | None, str], None] | None = None,
    batch_log_every: int = 1,
    batch_context: str = "",
    *,
    matcher: KeywordMatcher,
    seen_keys: set[tuple[Any, ...]],
    writer: csv.DictWriter,
    out_f: TextIO,
    preview_logged: list[int],
    app_display_name: str,
    store_region: str,
    flush_state: list[int] | None = None,
    flush_every: int = 3000,
) -> tuple[int, int]:
    """
    En yeni önce; tarih aralığı dışına düşünce durur.
    Tarih aralığına giren yorumlar bellekte birikmez; her yorumda keyword kontrolü, eşleşenler CSV'ye.
    Dönüş: (aralıkta taranan yorum sayısı, bu bölgede yeni yazılan eşleşen satır sayısı).
    """
    fs = flush_state if flush_state is not None else [0]

    n_scanned = 0
    n_matched = 0
    token = None
    page = 0
    warned_slow = False
    hinted_date_mismatch = False
    oldest_kept: date | None = None
    while True:
        page += 1
        batch, token = gp_reviews(
            package,
            lang=lang,
            country=country,
            sort=Sort.NEWEST,
            count=200,
            continuation_token=token,
        )
        if not batch:
            break
        stop = False
        before_ct = n_scanned
        sample_new: str | None = None
        raw_days: list[date] = []
        for r in batch:
            rd = _review_calendar_date(r.get("at"))
            if rd is not None:
                raw_days.append(rd)
        for r in batch:
            at_val = r.get("at")
            rd = _review_calendar_date(at_val)
            if rd is None:
                continue
            if rd > date_to:
                continue
            if rd < date_from:
                stop = True
                break
            n_scanned += 1
            txt = (r.get("content") or "").strip()
            date_out = (
                at_val.isoformat()
                if isinstance(at_val, datetime)
                else (rd.isoformat() if rd else "")
            )
            row = {
                "platform": "android",
                "app": package,
                "review_id": r.get("reviewId"),
                "user": r.get("userName"),
                "rating": r.get("score"),
                "date": date_out,
                "text": txt,
                "reply": (r.get("replyContent") or "").strip() or None,
            }
            if sample_new is None and txt:
                sample_new = txt
            if oldest_kept is None or rd < oldest_kept:
                oldest_kept = rd
            if _match_and_write_row(
                row,
                matcher,
                seen_keys,
                app_display_name,
                store_region,
                writer,
                out_f,
                preview_logged,
                log,
                fs,
                flush_every,
            ):
                n_matched += 1
        added = n_scanned - before_ct
        if on_batch:
            on_batch(n_scanned, page, added, oldest_kept, batch_context)

        should_log_batch = (
            batch_log_every <= 1
            or page == 1
            or page % batch_log_every == 0
            or stop
            or not token
        )
        if log:
            if page == 1:
                log(
                    f"  · Play: mağazadan çekiliyor (takvim: {date_from} … {date_to}, her iki uç dahil)…"
                )
            if (
                page == 1
                and added == 0
                and raw_days
                and not hinted_date_mismatch
                and max(raw_days) > date_to
            ):
                hinted_date_mismatch = True
                log(
                    f"  ↳ Önemli: Gelen en yeni yorumlar {min(raw_days)} – {max(raw_days)} "
                    f"tarihli; bitiş tarihiniz {date_to}. Şimdilik hepsi aralık dışı sayılıyor. "
                    f"Çözüm: bitişi {max(raw_days).year} sonuna veya bugüne alın. "
                    f"Sadece geçmiş bir yıl (ör. 2025) istiyorsanız, en yeniden eskiye tarandığı için "
                    f"o yıla ulaşmak çok sayfa (uzun süre) gerektirebilir."
                )
            if added > 0 and should_log_batch:
                log(f"  · +{added} yorum (toplam {n_scanned}, parti {page})")
                if sample_new:
                    log(f"  ↳ örnek: {_truncate_for_log(sample_new)}")
            elif n_scanned == 0 and page == 10 and not warned_slow:
                log(
                    "  · Play: hâlâ aralığa giren yorum yok — tarih çok darsa veya yalnızca eski yıllar "
                    "seçiliyse çok partide 0 normal; bitiş yılını güncellediyseniz beklemeye devam…"
                )
                warned_slow = True
        if stop or not token:
            break
        time.sleep(pause_sec)
    if log:
        log(
            f"  · Play: bitti — aralıkta {n_scanned} yorum tarandı, "
            f"{n_matched} eşleşme yazıldı, {page} parti"
        )
    return n_scanned, n_matched


def _ios_label(entry: dict[str, Any], key: str) -> str | None:
    v = entry.get(key)
    if isinstance(v, dict) and "label" in v:
        return str(v["label"])
    return None


def fetch_ios_reviews_rss(
    app_id: int,
    country: str,
    date_from: date,
    date_to: date,
    max_pages: int = 10,
    pause_sec: float = 0.5,
    log: Callable[[str], None] | None = None,
    *,
    matcher: KeywordMatcher,
    seen_keys: set[tuple[Any, ...]],
    writer: csv.DictWriter,
    out_f: TextIO,
    preview_logged: list[int],
    app_display_name: str,
    store_region: str,
    flush_state: list[int] | None = None,
    flush_every: int = 3000,
) -> tuple[int, int]:
    """
    iTunes müşteri yorumları RSS (JSON). Sayfa başına ~50, en fazla 10 sayfa.
    Yorumlar bellekte birikmez; eşleşenler CSV'ye yazılır.
    Dönüş: (aralıkta taranan yorum sayısı, bu bölgede yeni yazılan eşleşen satır sayısı).
    """
    fs = flush_state if flush_state is not None else [0]
    n_scanned = 0
    n_matched = 0
    base = f"https://itunes.apple.com/{country}/rss/customerreviews/page={{}}/id={app_id}/sortby=mostrecent/json"

    if log:
        log(f"  · App Store: RSS okunuyor (en fazla {max_pages} sayfa)…")

    for page in range(1, max_pages + 1):
        url = base.format(page)
        r = requests.get(url, timeout=60)
        r.raise_for_status()
        data = r.json()
        feed = data.get("feed") or {}
        entries = feed.get("entry") or []
        if isinstance(entries, dict):
            entries = [entries]
        if not entries:
            break

        stop = False
        before_ct = n_scanned
        sample_new: str | None = None
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            rid = _ios_label(entry, "id")
            rating_label = None
            if isinstance(entry.get("im:rating"), dict):
                rating_label = _ios_label(entry, "im:rating")
            content = _ios_label(entry, "content")
            updated = _ios_label(entry, "updated")
            if not content and not rating_label:
                continue
            if not updated:
                continue
            try:
                at = dateparser.parse(updated)
            except (ValueError, TypeError):
                continue
            if at.tzinfo:
                at = at.replace(tzinfo=None)
            rd = at.date()
            if rd > date_to:
                continue
            if rd < date_from:
                stop = True
                break
            n_scanned += 1
            ra = None
            if rating_label and rating_label.isdigit():
                ra = int(rating_label)
            author = None
            ath = entry.get("author")
            if isinstance(ath, dict):
                nm = ath.get("name")
                if isinstance(nm, dict) and "label" in nm:
                    author = str(nm["label"])
            txt = (content or "").strip()
            row = {
                "platform": "ios",
                "app": str(app_id),
                "review_id": rid,
                "user": author,
                "rating": ra,
                "date": at.isoformat(),
                "text": txt,
                "reply": None,
            }
            if sample_new is None and txt:
                sample_new = txt
            if _match_and_write_row(
                row,
                matcher,
                seen_keys,
                app_display_name,
                store_region,
                writer,
                out_f,
                preview_logged,
                log,
                fs,
                flush_every,
            ):
                n_matched += 1

        added = n_scanned - before_ct
        if log and added > 0:
            log(f"  · App Store: +{added} yorum (toplam {n_scanned}, sayfa {page})")
            if sample_new:
                log(f"  ↳ örnek: {_truncate_for_log(sample_new)}")

        if stop:
            break
        time.sleep(pause_sec)

    if log:
        log(
            f"  · App Store: bitti — aralıkta {n_scanned} yorum tarandı, "
            f"{n_matched} eşleşme yazıldı (RSS sınırı dahil)"
        )

    return n_scanned, n_matched


def _coerce_date(v: Any) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return parse_day(str(v))


def _build_targets(apps_raw: list[dict[str, Any]] | None) -> list[AppTarget]:
    targets: list[AppTarget] = []
    for a in apps_raw or []:
        pkg = (a.get("android_package") or "").strip() or None
        ios_id = a.get("ios_app_id")
        if ios_id is not None and str(ios_id).strip() != "":
            try:
                ios_id = int(float(str(ios_id).strip()))
            except (ValueError, TypeError):
                ios_id = None
        else:
            ios_id = None
        targets.append(
            AppTarget(
                name=str(a.get("name", pkg or ios_id or "app")),
                android_package=pkg,
                ios_app_id=ios_id,
            )
        )
    return targets


def parse_locale_config(cfg: dict[str, Any]) -> tuple[list[str], list[tuple[str, str]]]:
    """iOS ülke kodları ve (Play dil, Play ülke) çiftleri; eski tek alanlarla uyumlu."""
    ios_list: list[str] = []
    raw_ios = cfg.get("ios_countries")
    if isinstance(raw_ios, list):
        for x in raw_ios:
            s = str(x).strip().lower()
            if s:
                ios_list.append(s)
    if not ios_list:
        s = str(cfg.get("ios_country", "us") or "us").strip().lower()
        ios_list = [s]

    pairs: list[tuple[str, str]] = []
    raw_al = cfg.get("android_locales")
    if isinstance(raw_al, list):
        for item in raw_al:
            if isinstance(item, dict):
                lang = str(item.get("lang", "")).strip().lower()
                country = str(item.get("country", "")).strip().lower()
                if lang and country:
                    pairs.append((lang, country))
    if not pairs:
        lang = str(cfg.get("android_lang", "en")).strip().lower()
        country = str(cfg.get("android_country", "us")).strip().lower()
        pairs = [(lang, country)]

    return ios_list, pairs


def _review_dedupe_key(row: dict[str, Any]) -> tuple[Any, ...]:
    rid = row.get("review_id")
    return (row.get("platform"), str(row.get("app", "")), str(rid) if rid is not None else "")


def _match_and_write_row(
    row: dict[str, Any],
    matcher: KeywordMatcher,
    seen_keys: set[tuple[Any, ...]],
    app_display_name: str,
    store_region: str,
    writer: csv.DictWriter,
    out_f: TextIO,
    preview_logged: list[int],
    log_fn: Callable[[str], None] | None,
    flush_state: list[int],
    flush_every: int,
) -> bool:
    """Tek yorum satırında keyword eşleşirse CSV'ye yazar; yeni eşleşme ise True."""
    text = (row.get("text") or "").strip()
    if not text:
        return False
    hits = matcher.match(text)
    if not hits:
        return False
    key = _review_dedupe_key(row)
    if key in seen_keys:
        return False
    seen_keys.add(key)
    row["app_display_name"] = app_display_name
    row["keywords_matched"] = ";".join(hits)
    row["store_region"] = store_region
    writer.writerow(row)
    flush_state[0] += 1
    if flush_state[0] >= flush_every:
        out_f.flush()
        flush_state[0] = 0
    if log_fn and preview_logged[0] < 50:
        log_fn(f"  ✓ eşleşme [{'; '.join(hits)}]: {_truncate_for_log(text)}")
        preview_logged[0] += 1
    return True


def run_pipeline(
    cfg: dict[str, Any],
    keywords: list[str],
    out_csv: Path,
    log: Callable[[str], None] | None = None,
    play_batch_callback: Callable[[int, int, int, date | None, str], None] | None = None,
    play_batch_log_every: int = 1,
) -> int:
    """Ayar sözlüğü + keyword listesi ile çalıştırır; eşleşen satır sayısını döner."""
    if not keywords:
        raise ValueError("Keyword listesi boş.")

    def _log(msg: str) -> None:
        if log:
            log(msg)
        else:
            print(msg, flush=True)

    date_from = _coerce_date(cfg["date_from"])
    date_to = _coerce_date(cfg["date_to"])
    if date_from > date_to:
        raise ValueError(f"Başlangıç tarihi bitişten sonra olamaz: {date_from} > {date_to}")

    ios_list, android_pairs = parse_locale_config(cfg)

    targets = _build_targets(cfg.get("apps"))

    seen_keys: set[tuple[Any, ...]] = set()
    preview_logged = [0]
    total_matched = 0

    matcher = KeywordMatcher(keywords)
    _log(
        f"Tarih: {date_from} … {date_to} · {len(keywords)} kelime · {len(targets)} uygulama · "
        f"eşleştirme: {matcher.engine_label()}"
    )
    _log(
        f"Mağaza bölgeleri — iOS: {', '.join(ios_list)} · Play: "
        + ", ".join(f"{a}-{b}" for a, b in android_pairs)
    )
    _log(
        "CSV: app_display_name = config’deki uygulama adı; date = yorumun yazıldığı zaman; "
        "app = Play paket adı veya App Store sayısal id; store_region = bölge kodu."
    )

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "app_display_name",
        "platform",
        "app",
        "store_region",
        "review_id",
        "date",
        "rating",
        "keywords_matched",
        "text",
        "user",
        "reply",
    ]

    flush_state = [0]

    with out_csv.open("w", encoding="utf-8-sig", newline="") as out_f:
        w = csv.DictWriter(out_f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()

        for t in targets:
            if t.android_package:
                for lang, country in android_pairs:
                    store_label = f"{lang}_{country}"
                    _log(
                        f"[Android] {t.name} — {t.android_package} · Play [{lang}/{country}]"
                    )
                    try:
                        n_raw, matched_here = fetch_android_reviews(
                            t.android_package,
                            lang,
                            country,
                            date_from,
                            date_to,
                            log=_log,
                            on_batch=play_batch_callback,
                            batch_log_every=play_batch_log_every,
                            batch_context=store_label,
                            matcher=matcher,
                            seen_keys=seen_keys,
                            writer=w,
                            out_f=out_f,
                            preview_logged=preview_logged,
                            app_display_name=t.name,
                            store_region=store_label,
                            flush_state=flush_state,
                        )
                    except Exception as e:
                        _log(f"  Hata: {e}")
                        n_raw, matched_here = 0, 0
                    total_matched += matched_here
                    _log(
                        f"  → Play [{store_label}]: {n_raw} yorum tarandı; "
                        f"yeni eşleşen satır {matched_here} (daha önce eklenenlerle çakışanlar atlandı)"
                    )

            if t.ios_app_id is not None:
                for ic in ios_list:
                    _log(f"[iOS] {t.name} — id {t.ios_app_id} · App Store [{ic}]")
                    try:
                        n_raw, matched_here = fetch_ios_reviews_rss(
                            t.ios_app_id,
                            ic,
                            date_from,
                            date_to,
                            log=_log,
                            matcher=matcher,
                            seen_keys=seen_keys,
                            writer=w,
                            out_f=out_f,
                            preview_logged=preview_logged,
                            app_display_name=t.name,
                            store_region=ic,
                            flush_state=flush_state,
                        )
                    except Exception as e:
                        _log(f"  Hata: {e}")
                        n_raw, matched_here = 0, 0
                    total_matched += matched_here
                    _log(
                        f"  → App Store [{ic}]: {n_raw} yorum tarandı; "
                        f"yeni eşleşen satır {matched_here} (yinelenenler atlandı)"
                    )

        out_f.flush()

    if preview_logged[0] >= 50 and total_matched > 50:
        _log(
            f"  … en fazla 50 eşleşme önizlemesi yukarıda; CSV’de toplam {total_matched} satır"
        )

    _log(f"Tamam: {total_matched} satır -> {out_csv}")
    return total_matched


def run(
    config_path: Path,
    out_csv: Path,
) -> None:
    cfg = load_config(config_path)
    kw_path = Path(cfg["keywords_file"])
    if not kw_path.is_absolute():
        kw_path = (config_path.parent / kw_path).resolve()
    keywords = load_keywords(kw_path)
    if not keywords:
        print("Keyword listesi boş.", file=sys.stderr)
        sys.exit(1)

    run_pipeline(cfg, keywords, out_csv)


def main() -> None:
    p = argparse.ArgumentParser(description="Keyword + tarih filtreli mağaza yorumları")
    p.add_argument(
        "--config",
        type=Path,
        default=Path("config.yaml"),
        help="YAML ayar dosyası (varsayılan: config.yaml)",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=Path("output") / "matched_reviews.csv",
        help="Çıktı CSV",
    )
    args = p.parse_args()
    if not args.config.exists():
        print(f"Config bulunamadı: {args.config}", file=sys.stderr)
        print("config.example.yaml dosyasını config.yaml olarak kopyalayın.", file=sys.stderr)
        sys.exit(1)
    run(args.config, args.out)


if __name__ == "__main__":
    main()
