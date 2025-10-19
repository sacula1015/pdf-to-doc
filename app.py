import os
import io
import zipfile
from pathlib import Path

import streamlit as st
from PIL import Image
import pytesseract

# Prefer pypdfium2 for PDF rendering (no Poppler dependency)
try:
    import pypdfium2 as pdfium
    HAS_PYPDFIUM2 = True
except Exception:
    HAS_PYPDFIUM2 = False

# Optional fallback: pdf2image (requires poppler-utils on system)
try:
    from pdf2image import convert_from_bytes as pdf2img_from_bytes
    HAS_PDF2IMAGE = True
except Exception:
    HAS_PDF2IMAGE = False

st.set_page_config(page_title="Batch PDF ➜ OCR (中文/English)", layout="wide")

st.title("📄➡️🔤 PDF OCR 批次工具 by dongying")
st.caption("支援中文（繁/簡）與英文；可選 Big5 / ASCII 編碼輸出；可預覽頁面影像與 OCR 文字。\n")
          

with st.sidebar:
    st.header("⚙️ 設定")
    ocr_lang = st.selectbox("OCR 語言 (lang)", ["chi_tra", "chi_sim", "eng"], index=0,
                            help="繁中：chi_tra；簡中：chi_sim；英文：eng")
    psm = st.selectbox("Tesseract PSM (版面模式)", [3, 6, 11, 12, 4],
                       index=1, help="常用：6 (單一統一區塊文字)、3 (自動)、11/12 (稀疏文字)。")
    oem = st.selectbox("Tesseract OEM (引擎)", [3, 1], index=0, help="3=預設(最佳化)，1=LSTM")
    dpi = st.slider("渲染 DPI (影像解晰度)", min_value=150, max_value=400, value=300, step=25)
    preview_pages = st.slider("預覽頁數 (每份 PDF)", min_value=1, max_value=8, value=3)
    extract_strategy = st.radio("頁面合併策略", ["逐頁合併(保留分頁)", "直接合併"], index=0)
    encoding_choice = st.multiselect("另存編碼", ["big5", "ascii"], default=["big5"],
                                     help="UTF-8 版本一定會輸出；這裡可額外輸出 Big5 或 ASCII 版本（無法表示的字將依錯誤策略處理）。")
    encoding_errors = st.selectbox("編碼錯誤策略", ["ignore", "replace"], index=0,
                                   help="'ignore' 直接略過無法編碼字；'replace' 以 ? 等替代符號取代。")

    st.divider()
    st.subheader("📦 進階選項")
    keep_per_page_files = st.checkbox("也輸出『逐頁文字檔』", value=False)
    show_ocr_overlay = st.checkbox("預覽同時顯示 OCR 片段", value=True)

st.write("### 1) 上傳 PDF 檔（可多檔）")
uploaded_files = st.file_uploader("選擇多個 PDF", type=["pdf"], accept_multiple_files=True)

def system_tesseract_ok(lang: str) -> bool:
    # Check tesseract installed & language traineddata available
    try:
        # Test version
        _ = pytesseract.get_tesseract_version()
        # Test lang availability by running a tiny OCR on a 1x1 image (won't actually detect text)
        im = Image.new("RGB", (1,1), "white")
        try:
            _ = pytesseract.image_to_string(im, lang=lang)
            return True
        except pytesseract.TesseractError:
            return False
    except Exception:
        return False

def render_pdf_pages_to_images(pdf_bytes: bytes, dpi: int):
    """Return list[Image.Image]."""
    images = []
    if HAS_PYPDFIUM2:
        try:
            pdf = pdfium.PdfDocument(io.BytesIO(pdf_bytes))
            n_pages = len(pdf)
            for i in range(n_pages):
                page = pdf[i]
                pil_image = page.render(scale=dpi/72).to_pil()
                images.append(pil_image)
            return images
        except Exception as e:
            st.warning(f"pypdfium2 渲染失敗，改用 pdf2image。錯誤：{e}")
    if HAS_PDF2IMAGE:
        try:
            pages = pdf2img_from_bytes(pdf_bytes, dpi=dpi)
            return pages
        except Exception as e:
            st.error(f"pdf2image 渲染也失敗：{e}")
            return []
    st.error("沒有可用的 PDF 渲染器。請安裝 pypdfium2 或 pdf2image（以及 poppler）。")
    return []

def ocr_image(img: Image.Image, lang: str, psm: int, oem: int) -> str:
    config = f"--psm {psm} --oem {oem}"
    txt = pytesseract.image_to_string(img, lang=lang, config=config)
    return txt

def encode_text_variants(text_utf8: str, encodings: list[str], errors: str = "ignore"):
    outputs = {"utf-8": text_utf8}
    for enc in encodings:
        try:
            outputs[enc] = text_utf8.encode(enc, errors=errors).decode(enc, errors=errors)
        except LookupError:
            outputs[enc] = f"[編碼 {enc} 不支援於此環境]"
    return outputs

def make_zip(bytes_map: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, b in bytes_map.items():
            zf.writestr(name, b)
    return buf.getvalue()

if uploaded_files:
    st.write("### 2) 預覽與處理")
    if not system_tesseract_ok(ocr_lang):
        st.warning(f"⚠️ 系統 Tesseract 或語言包 `{ocr_lang}` 可能未就緒。請確認已安裝 Tesseract 與對應語言資料。")

    all_outputs_for_zip: dict[str, bytes] = {}
    for uf in uploaded_files:
        st.divider()
        colL, colR = st.columns([1,1.2], vertical_alignment="top")
        with colL:
            st.subheader(f"📘 {uf.name}")
            pdf_bytes = uf.read()
            images = render_pdf_pages_to_images(pdf_bytes, dpi=dpi)
            if not images:
                st.error("無法渲染此 PDF，略過。")
                continue

            n_pages = len(images)
            st.write(f"頁數：**{n_pages}**")

            # Show previews
            show_n = min(preview_pages, n_pages)
            st.write(f"預覽前 {show_n} 頁：")
            for idx in range(show_n):
                st.image(images[idx], caption=f"Page {idx+1}", use_column_width=True)

        with colR:
            st.subheader("🧾 OCR 結果（節錄）")
            per_page_texts = []
            progress = st.progress(0.0, text="OCR 處理中...")

            for i, img in enumerate(images):
                try:
                    txt = ocr_image(img, ocr_lang, psm=psm, oem=oem)
                except pytesseract.TesseractError as e:
                    st.error(f"Tesseract 錯誤（Page {i+1}）：{e}")
                    txt = ""
                per_page_texts.append(txt)
                progress.progress((i+1)/len(images), text=f"處理第 {i+1}/{len(images)} 頁")

            progress.empty()

            if extract_strategy.startswith("逐頁"):
                sep = "\n\n" + ("-"*40) + f"\n[[ Page Break ]]\n" + ("-"*40) + "\n\n"
                merged = sep.join(per_page_texts)
            else:
                merged = "\n".join(per_page_texts)

            # Preview snippet
            if show_ocr_overlay:
                st.text_area("OCR 文字預覽（前 1500 字）", merged[:1500], height=300)

            # Save outputs
            stem = Path(uf.name).stem
            utf8_text = merged

            # Always save UTF-8
            utf8_name = f"{stem}_ocr_utf8.txt"
            all_outputs_for_zip[utf8_name] = utf8_text.encode("utf-8")

            # Optional per-page files
            if keep_per_page_files:
                for i, page_txt in enumerate(per_page_texts, start=1):
                    all_outputs_for_zip[f"{stem}_p{i:03d}_utf8.txt"] = page_txt.encode("utf-8")

            # Encoded variants
            encoded_map = encode_text_variants(utf8_text, encoding_choice, errors=encoding_errors)
            for enc_name, enc_text in encoded_map.items():
                if enc_name == "utf-8":
                    continue
                all_outputs_for_zip[f"{stem}_ocr_{enc_name}.txt"] = enc_text.encode(enc_name, errors=encoding_errors)

    if all_outputs_for_zip:
        zip_bytes = make_zip(all_outputs_for_zip)
        st.download_button("⬇️ 下載全部結果 (ZIP)", data=zip_bytes, file_name="ocr_results.zip")
else:
    st.info("請先上傳至少一個 PDF。")

st.markdown("---")
st.markdown("**提示**：若需更佳辨識率，可提高 DPI；若是掃描雜訊多的文件，嘗試 PSM=11/12。")
st.markdown("**中文語言包**：繁體 `chi_tra`、簡體 `chi_sim`。請確認 Tesseract 已安裝對應語言資料。")

#streamlit run "c:\Users\wang8\OneDrive\桌面\國防醫\pdf_ocr_streamlit_app\app.py"

