from pdf2image import convert_from_path
import pytesseract

def pdf_to_text(pdf_path, input_language='spa'):
    pages = convert_from_path(pdf_path, dpi=300)

    final_text = ""
    for i, page_image in enumerate(pages):
        text_page = pytesseract.image_to_string(page_image, lang=input_language)
        final_text += f"--- Page {i+1} ---\n{text_page}\n"

    return final_text

