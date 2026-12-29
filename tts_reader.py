#!/usr/bin/env python3
"""
Document & Web Article Reader for Speak a Loud Universal.

Extracts clean spoken text from:
1. PDF documents (using `pdftotext`, single page or whole document)
2. EPUB ebooks (standard python `zipfile` + XHTML spine parser)
3. Web URLs (HTTP article extraction with boilerplate filtering)

Supports speaking immediately or loading chapters/pages directly into
the Playback Queue ($XDG_RUNTIME_DIR/speak-aloud-$UID/queue.json).
"""

import argparse
import html
from html.parser import HTMLParser
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import zipfile
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from tts_text_processor import (
    READING_STATE_PATH,
    TTSSettingsStore,
    clean_and_filter_text,
    get_runtime_dir,
    get_sanitized_env,
    load_queue,
    load_queue_state,
    save_queue,
    save_queue_state,
    to_bool,
)

logger = logging.getLogger('tts-reader')


def _get_doc_fingerprint(path: str) -> str:
    """Generate persistent fingerprint for a document based on realpath and size."""
    try:
        rpath = os.path.realpath(path)
        st = os.stat(rpath)
        raw = f"{rpath}:{st.st_size}:{st.st_mtime}"
        import hashlib
        return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]
    except OSError:
        import hashlib
        return hashlib.sha256(path.encode('utf-8')).hexdigest()[:16]


def get_reading_state(file_path: str) -> Optional[Dict[str, Any]]:
    """Retrieve saved reading progress for a document from ~/.local/share/speak-aloud/reading_state.json."""
    if not os.path.isfile(READING_STATE_PATH):
        return None
    try:
        with open(READING_STATE_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
        fp = _get_doc_fingerprint(file_path)
        return data.get(fp)
    except Exception:
        return None


def _load_reader_filter_kwargs() -> Dict[str, Any]:
    """Load document/academic skip filter settings with safe defaults."""
    try:
        cfg = TTSSettingsStore().load()
        return {
            'skip_citations': to_bool(cfg.get('skip_citations', 'no'), False),
            'skip_footnotes_captions': to_bool(cfg.get('skip_footnotes_captions', 'no'), False),
            'code_block_mode': cfg.get('code_block_mode', 'read'),
        }
    except Exception:
        return {}


def list_recent_documents(limit: int = 20) -> List[dict]:
    """Return recently opened documents from READING_STATE_PATH sorted by most recently opened."""
    if not os.path.isfile(READING_STATE_PATH):
        return []
    try:
        with open(READING_STATE_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return []
    except Exception:
        return []

    entries: List[dict] = []
    for fp, info in data.items():
        if not isinstance(info, dict):
            continue
        item = dict(info)
        item.setdefault('fingerprint', fp)
        entries.append(item)

    entries.sort(key=lambda e: str(e.get('updated_at') or ''), reverse=True)
    max_items = max(0, int(limit))
    return entries[:max_items]


def save_reading_state(file_path: str, chapter: int, total_chapters: int, title: str = '') -> None:
    """Save audiobook / document reading progress atomically."""
    os.makedirs(os.path.dirname(READING_STATE_PATH), mode=0o700, exist_ok=True)
    fp = _get_doc_fingerprint(file_path)
    state = {}
    if os.path.isfile(READING_STATE_PATH):
        try:
            with open(READING_STATE_PATH, 'r', encoding='utf-8') as f:
                state = json.load(f)
        except Exception:
            state = {}
    state[fp] = {
        'file_path': os.path.realpath(file_path),
        'title': title or os.path.basename(file_path),
        'last_chapter': chapter,
        'total_chapters': total_chapters,
        'updated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }
    tmp_path = f"{READING_STATE_PATH}.tmp.{os.getpid()}"
    try:
        with open(tmp_path, 'w', encoding='utf-8') as f:
            json.dump(state, f, indent=2)
        os.replace(tmp_path, READING_STATE_PATH)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


class SimpleHTMLTextExtractor(HTMLParser):
    """Clean HTML-to-text parser that strips boilerplate tags (script, style, nav, footer)."""

    SKIP_TAGS = {'script', 'style', 'nav', 'header', 'footer', 'aside', 'svg', 'noscript'}
    BLOCK_TAGS = {'p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'article', 'section', 'br'}

    def __init__(self):
        super().__init__()
        self._skip_depth = 0
        self._pieces: List[str] = []
        self.title: str = ''
        self._in_title = False

    def handle_starttag(self, tag: str, attrs):
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth += 1
        elif t == 'title':
            self._in_title = True
        elif t in self.BLOCK_TAGS:
            self._pieces.append('\n')

    def handle_endtag(self, tag: str):
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif t == 'title':
            self._in_title = False
        elif t in self.BLOCK_TAGS:
            self._pieces.append('\n')

    def handle_data(self, data: str):
        if self._in_title and not self.title:
            self.title = data.strip()
        elif self._skip_depth == 0:
            self._pieces.append(data)

    def get_text(self) -> str:
        raw = ''.join(self._pieces)
        lines = [line.strip() for line in raw.splitlines()]
        # Collapse multiple blank lines
        cleaned = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()
        return html.unescape(cleaned)


def extract_from_pdf(
    pdf_path: str,
    page: Optional[int] = None,
    margin_crop_pct: Optional[int] = None,
) -> List[Dict[str, str]]:
    """Extract text from PDF pages using PyMuPDF (when margin cropping is requested) or pdftotext."""
    if not os.path.isfile(pdf_path):
        raise FileNotFoundError(f'PDF file not found: {pdf_path}')

    base_name = os.path.splitext(os.path.basename(pdf_path))[0]
    filter_kwargs = _load_reader_filter_kwargs()

    if margin_crop_pct is None:
        try:
            margin_crop_pct = int(TTSSettingsStore().load().get('pdf_margin_crop_pct', '0') or '0')
        except Exception:
            margin_crop_pct = 0
    margin_crop_pct = max(0, min(25, int(margin_crop_pct or 0)))

    # Prefer PyMuPDF (fitz) when margin cropping is enabled so running headers/footers are clipped cleanly
    if margin_crop_pct > 0:
        try:
            import fitz  # type: ignore

            results: List[Dict[str, str]] = []
            with fitz.open(pdf_path) as doc:
                total_pages = len(doc)
                if page is not None and page > 0:
                    if page > total_pages:
                        return []
                    page_indices = [page - 1]
                else:
                    page_indices = list(range(total_pages))

                for p_idx in page_indices:
                    pg = doc[p_idx]
                    rect = pg.rect
                    crop_h = rect.height * (margin_crop_pct / 100.0)
                    clip = fitz.Rect(rect.x0, rect.y0 + crop_h, rect.x1, rect.y1 - crop_h)
                    if clip.y1 > clip.y0:
                        raw_txt = pg.get_text('text', clip=clip)
                    else:
                        raw_txt = pg.get_text('text')
                    clean_p = clean_and_filter_text(raw_txt, **filter_kwargs)
                    if page is not None and page > 0:
                        return [{'title': f'{base_name} — Page {page}', 'text': clean_p}]
                    if len(clean_p.split()) >= 3:
                        results.append({
                            'title': f'{base_name} — Page {p_idx + 1}',
                            'text': clean_p,
                        })
            return results
        except ImportError:
            pass
        except Exception as exc:
            logger.debug('PyMuPDF margin-cropped extraction failed, falling back to pdftotext: %s', exc)

    pdftotext = shutil.which('pdftotext')
    if not pdftotext:
        raise RuntimeError('pdftotext utility is not installed. Install poppler-utils.')

    if page is not None and page > 0:
        cmd = [pdftotext, '-f', str(page), '-l', str(page), '-layout', pdf_path, '-']
        res = subprocess.run(cmd, capture_output=True, text=True, check=True, env=get_sanitized_env())
        txt = clean_and_filter_text(res.stdout, **filter_kwargs)
        return [{'title': f'{base_name} — Page {page}', 'text': txt}]

    # Extract all pages delimited by FormFeed (\x0c)
    cmd = [pdftotext, '-layout', pdf_path, '-']
    res = subprocess.run(cmd, capture_output=True, text=True, check=True, env=get_sanitized_env())
    raw_pages = res.stdout.split('\x0c')
    results: List[Dict[str, str]] = []

    for i, p_raw in enumerate(raw_pages):
        clean_p = clean_and_filter_text(p_raw, **filter_kwargs)
        if len(clean_p.split()) >= 3:
            results.append({
                'title': f'{base_name} — Page {i + 1}',
                'text': clean_p,
            })

    return results


def extract_from_epub(epub_path: str) -> List[Dict[str, str]]:
    """Extract chapters from EPUB container using standard zipfile and xml parser."""
    if not os.path.isfile(epub_path):
        raise FileNotFoundError(f'EPUB file not found: {epub_path}')

    base_name = os.path.splitext(os.path.basename(epub_path))[0]
    results: List[Dict[str, str]] = []

    with zipfile.ZipFile(epub_path, 'r') as z:
        # 1. Parse META-INF/container.xml to find OPF path
        try:
            container_xml = z.read('META-INF/container.xml')
            c_tree = ET.fromstring(container_xml)
            rootfile = c_tree.find('.//{*}rootfile')
            if rootfile is None or 'full-path' not in rootfile.attrib:
                raise ValueError('Invalid EPUB: rootfile not found in container.xml')
            opf_path = rootfile.attrib['full-path']
        except Exception as exc:
            raise ValueError(f'Cannot parse EPUB container: {exc}')

        opf_dir = os.path.dirname(opf_path)
        opf_xml = z.read(opf_path)
        opf_tree = ET.fromstring(opf_xml)

        # 2. Extract manifest items (id -> href)
        manifest: Dict[str, str] = {}
        for item in opf_tree.findall('.//{*}manifest/{*}item'):
            iid = item.attrib.get('id')
            href = item.attrib.get('href')
            if iid and href:
                full_href = os.path.normpath(os.path.join(opf_dir, href)) if opf_dir else href
                manifest[iid] = full_href

        # 3. Follow spine items in reading order
        spine_items = [ref.attrib.get('idref') for ref in opf_tree.findall('.//{*}spine/{*}itemref')]

        chapter_idx = 1
        for iid in spine_items:
            href = manifest.get(iid)
            if not href or href not in z.namelist():
                continue
            try:
                raw_html = z.read(href).decode('utf-8', errors='replace')
                parser = SimpleHTMLTextExtractor()
                parser.feed(raw_html)
                txt = clean_and_filter_text(parser.get_text(), **_load_reader_filter_kwargs())
                if len(txt.split()) >= 5:
                    ch_title = parser.title or f'{base_name} — Chapter {chapter_idx}'
                    results.append({
                        'title': ch_title,
                        'text': txt,
                    })
                    chapter_idx += 1
            except Exception as e:
                logger.debug('Skipping EPUB item %s: %s', href, e)

    return results


def extract_from_url(url: str, timeout: float = 10.0, use_sandbox: bool = True) -> Dict[str, str]:
    """Fetch article webpage and extract clean readable text."""
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url

    # Sandbox Isolation via Bubblewrap: isolate home and private credentials
    if use_sandbox and os.environ.get('SPEAK_ALOUD_SANDBOXED') != '1':
        bwrap = shutil.which('bwrap')
        if bwrap:
            try:
                cmd = [
                    bwrap,
                    '--ro-bind', '/', '/',
                    '--tmpfs', '/home',
                    '--ro-bind', SCRIPT_DIR, SCRIPT_DIR,
                    '--tmpfs', '/tmp',
                    '--proc', '/proc',
                    '--dev', '/dev',
                    '--unshare-all',
                    '--share-net',
                    '--setenv', 'SPEAK_ALOUD_SANDBOXED', '1',
                    sys.executable,
                    os.path.abspath(__file__),
                    '--sandbox-fetch', url,
                ]
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout + 3.0,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    data = json.loads(proc.stdout)
                    if isinstance(data, dict) and 'text' in data:
                        return data
            except Exception:
                # If sandbox execution fails for any reason, safely fall through to direct fetch
                pass

    headers = {
        'User-Agent': (
            'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36'
        ),
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9,ar;q=0.8,de;q=0.7',
    }

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content_type = resp.headers.get('Content-Type', '')
            charset = 'utf-8'
            if 'charset=' in content_type.lower():
                charset = content_type.lower().split('charset=')[-1].split(';')[0].strip()
            raw_html = resp.read().decode(charset, errors='replace')
    except Exception as exc:
        raise RuntimeError(f'Failed to fetch URL {url}: {exc}')

    parser = SimpleHTMLTextExtractor()
    parser.feed(raw_html)
    raw_text = parser.get_text()
    cleaned_text = clean_and_filter_text(raw_text, **_load_reader_filter_kwargs())

    title = parser.title.strip() if parser.title else url
    return {
        'title': title,
        'text': cleaned_text,
        'url': url,
    }


def enqueue_documents(docs: List[Dict[str, str]], source: str = 'reader') -> int:
    """Append extracted document chapters/pages to the Playback Queue."""
    items = load_queue()
    count = 0
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    for d in docs:
        text = d.get('text', '').strip()
        if not text:
            continue
        items.append({
            'id': f'item_{uuid.uuid4().hex[:8]}',
            'title': d.get('title', 'Document Passage')[:90],
            'text': text,
            'source': source,
            'created_at': now,
        })
        count += 1
    if count > 0:
        save_queue(items)
    return count


def get_audio_duration_seconds(audio_path: str) -> float:
    """Measure exact duration of an audio file using ffprobe."""
    ffprobe = shutil.which('ffprobe')
    if not ffprobe or not os.path.isfile(audio_path):
        return 0.0
    try:
        res = subprocess.run(
            [ffprobe, '-v', 'quiet', '-show_entries', 'format=duration', '-of', 'csv=p=0', audio_path],
            capture_output=True, text=True, timeout=5.0
        )
        if res.returncode == 0 and res.stdout.strip():
            return float(res.stdout.strip())
    except Exception:
        pass
    try:
        sz = os.path.getsize(audio_path)
        return round(sz / 16000.0, 2)
    except Exception:
        return 0.0


def bundle_documents_to_audiobook(
    docs: List[Dict[str, str]],
    output_path: str,
    book_title: Optional[str] = None,
    voice: Optional[str] = None,
    rate: Optional[str] = None,
) -> bool:
    """Synthesize and bundle multi-chapter documents into an MP3 or M4B audiobook with embedded chapter marks."""
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        sys.stderr.write("Error: ffmpeg is required to bundle audiobooks.\n")
        return False

    out_abs = os.path.abspath(output_path)
    os.makedirs(os.path.dirname(out_abs), exist_ok=True)
    temp_dir = tempfile.mkdtemp(prefix='tts_bundle_')

    try:
        from tts_synth_worker import synthesize_segment_sync
        from tts_text_processor import TTSSettingsStore, split_text_into_sentences

        settings = TTSSettingsStore().load()
        v = voice or settings.get('voice_en', 'en-US-JennyNeural')
        r = rate or settings.get('rate_en', '+0%')

        chapters_info: List[Dict[str, Any]] = []
        concat_files: List[str] = []
        current_time_ms = 0

        title = book_title or (docs[0].get('title') if docs else 'Audiobook')

        for idx, doc in enumerate(docs):
            ch_title = doc.get('title') or f"Chapter {idx + 1}"
            ch_text = doc.get('text', '').strip()
            if not ch_text:
                continue

            sys.stderr.write(f"[{idx + 1}/{len(docs)}] Synthesizing '{ch_title[:40]}'...\n")
            ch_out = os.path.join(temp_dir, f"chapter_{idx:04d}.mp3")

            sentences = split_text_into_sentences(ch_text)
            if len(sentences) <= 1:
                res = synthesize_segment_sync(ch_text, ch_out, voice=v, rate=r)
                if not res.get('ok') or not os.path.isfile(ch_out):
                    continue
            else:
                ch_parts = []
                for s_i, sent in enumerate(sentences):
                    s_path = os.path.join(temp_dir, f"ch_{idx:04d}_s{s_i:04d}.mp3")
                    res = synthesize_segment_sync(sent, s_path, voice=v, rate=r)
                    if res.get('ok') and os.path.isfile(s_path):
                        ch_parts.append(s_path)
                if not ch_parts:
                    continue
                part_list = os.path.join(temp_dir, f"ch_{idx:04d}_list.txt")
                with open(part_list, 'w', encoding='utf-8') as plf:
                    for cp in ch_parts:
                        plf.write(f"file '{cp}'\n")
                subprocess.run(
                    [ffmpeg, '-y', '-f', 'concat', '-safe', '0', '-i', part_list, '-c', 'copy', ch_out],
                    capture_output=True, timeout=60.0
                )

            dur_sec = get_audio_duration_seconds(ch_out)
            dur_ms = int(dur_sec * 1000)
            if dur_ms <= 0:
                continue

            chapters_info.append({
                'title': ch_title,
                'start_ms': current_time_ms,
                'end_ms': current_time_ms + dur_ms,
            })
            current_time_ms += dur_ms
            concat_files.append(ch_out)

        if not concat_files:
            sys.stderr.write("No audio chapters could be synthesized.\n")
            return False

        # Generate FFmpeg metadata file with chapters
        meta_path = os.path.join(temp_dir, 'metadata.txt')
        with open(meta_path, 'w', encoding='utf-8') as mf:
            mf.write(";FFMETADATA1\n")
            mf.write(f"title={title}\n")
            mf.write("artist=Speak a Loud Universal\n")
            mf.write("album=Speak a Loud Audiobooks\n\n")
            for ch in chapters_info:
                mf.write("[CHAPTER]\n")
                mf.write("TIMEBASE=1/1000\n")
                mf.write(f"START={ch['start_ms']}\n")
                mf.write(f"END={ch['end_ms']}\n")
                mf.write(f"title={ch['title']}\n\n")

        # Concat list file
        concat_list = os.path.join(temp_dir, 'concat.txt')
        with open(concat_list, 'w', encoding='utf-8') as cf:
            for cf_path in concat_files:
                cf.write(f"file '{cf_path}'\n")

        sys.stderr.write(f"Packaging {len(concat_files)} chapters into '{out_abs}'...\n")
        if out_abs.lower().endswith('.m4b'):
            cmd = [
                ffmpeg, '-y', '-f', 'concat', '-safe', '0', '-i', concat_list,
                '-i', meta_path, '-map_metadata', '1',
                '-c:a', 'aac', '-b:a', '128k', out_abs
            ]
        else:
            cmd = [
                ffmpeg, '-y', '-f', 'concat', '-safe', '0', '-i', concat_list,
                '-i', meta_path, '-map_metadata', '1',
                '-c', 'copy', out_abs
            ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=120.0)
        if res.returncode == 0 and os.path.isfile(out_abs):
            sys.stderr.write(f"Successfully packaged audiobook ({round(current_time_ms/60000.0, 1)} min): {out_abs}\n")
            return True
        else:
            sys.stderr.write(f"FFmpeg error: {res.stderr}\n")
            return False
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def extract_from_calibre(book_query: str = '') -> List[Dict[str, str]]:
    """Search local Calibre library via `calibredb list` and extract target book."""
    calibre_bin = shutil.which('calibredb')
    if not calibre_bin:
        sys.stderr.write("calibredb is not installed. Install Calibre via package manager.\n")
        return []
    try:
        proc = subprocess.run(
            [calibre_bin, 'list', '--fields', 'id,title,authors,formats', '--for-machine'],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        books = json.loads(proc.stdout)
        if not books:
            return []

        matched_book = None
        if book_query:
            q = book_query.lower()
            for b in books:
                if q in str(b.get('title', '')).lower() or q in str(b.get('authors', '')).lower():
                    matched_book = b
                    break
        if not matched_book:
            matched_book = books[0]

        formats = matched_book.get('formats', [])
        epub_path = next((f for f in formats if f.lower().endswith('.epub')), None)
        pdf_path = next((f for f in formats if f.lower().endswith('.pdf')), None)
        target_path = epub_path or pdf_path or (formats[0] if formats else None)
        if target_path and os.path.isfile(target_path):
            if target_path.lower().endswith('.epub'):
                return extract_from_epub(target_path)
            elif target_path.lower().endswith('.pdf'):
                return extract_from_pdf(target_path)
    except Exception as exc:
        sys.stderr.write(f"Calibre library extraction error: {exc}\n")
    return []


def main():
    parser = argparse.ArgumentParser(description='Speak a Loud Document & Web Article Reader')
    parser.add_argument('--file', help='Path to PDF or EPUB document')
    parser.add_argument('--page', type=int, help='Page number (PDF only, 1-based)')
    parser.add_argument('--url', help='Webpage URL to extract and read')
    parser.add_argument('--calibre', help='Search and read book title/author from local Calibre library')
    parser.add_argument('--queue', '-q', action='store_true', help='Enqueue extracted items instead of printing')
    parser.add_argument('--speak', action='store_true', help='Trigger speak.sh on the extracted text')
    parser.add_argument('--bundle', metavar='OUTPUT_FILE', help='Package all extracted chapters into a single MP3 or M4B audiobook')
    parser.add_argument('--resume', action='store_true', default=True, help='Resume from last saved reading position')
    parser.add_argument('--reset', action='store_true', help='Reset reading progress and start from chapter 1')
    parser.add_argument('--sandbox-fetch', help=argparse.SUPPRESS)

    args = parser.parse_args()

    if args.sandbox_fetch:
        doc = extract_from_url(args.sandbox_fetch, use_sandbox=False)
        print(json.dumps(doc))
        return

    docs: List[Dict[str, str]] = []

    if args.calibre:
        docs = extract_from_calibre(args.calibre)
    elif args.url:
        doc = extract_from_url(args.url)
        docs.append(doc)
    elif args.file:
        ext = os.path.splitext(args.file)[1].lower()
        if ext == '.pdf':
            docs = extract_from_pdf(args.file, page=args.page)
        elif ext == '.epub':
            docs = extract_from_epub(args.file)
        elif ext in ('.txt', '.md'):
            with open(args.file, 'r', encoding='utf-8', errors='replace') as f:
                content = clean_and_filter_text(f.read(), **_load_reader_filter_kwargs())
            base = os.path.basename(args.file)
            docs.append({'title': base, 'text': content})
        else:
            sys.stderr.write(f'Unsupported file format: {ext}\n')
            sys.exit(1)

        # Check and apply reading progress tracker
        if docs and not args.page:
            total_ch = len(docs)
            prev_state = get_reading_state(args.file)
            saved_ch = 0
            if prev_state and not args.reset and args.resume:
                last_ch = int(prev_state.get('last_chapter', 0) or 0)
                if 0 < last_ch < total_ch:
                    sys.stderr.write(f"Resuming '{args.file}' from Chapter/Page {last_ch + 1} of {total_ch}...\n")
                    docs = docs[last_ch:]
                    saved_ch = last_ch
            save_reading_state(args.file, chapter=saved_ch, total_chapters=total_ch, title=docs[0].get('title', ''))
    else:
        parser.print_help()
        sys.exit(1)

    if not docs:
        sys.stderr.write('No readable text content could be extracted.\n')
        sys.exit(1)

    if args.bundle:
        b_title = docs[0].get('title', 'Audiobook') if docs else 'Audiobook'
        ok = bundle_documents_to_audiobook(docs, output_path=args.bundle, book_title=b_title)
        sys.exit(0 if ok else 1)

    if args.queue:
        added = enqueue_documents(docs, source='file' if args.file else 'web')
        print(f'Enqueued {added} item(s) to Playback Queue.')
        sys.exit(0)

    combined_text = '\n\n'.join(d['text'] for d in docs if d.get('text'))
    if args.speak:
        speak_sh = os.path.join(SCRIPT_DIR, 'speak.sh')
        subprocess.run(['bash', speak_sh, '--text', combined_text], env=get_sanitized_env())
    else:
        sys.stdout.write(combined_text + '\n')


if __name__ == '__main__':
    main()
