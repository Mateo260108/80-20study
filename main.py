from dotenv import load_dotenv

import os

from utils import parse_index, pdf_to_text

load_dotenv()

index_path = os.getenv("INDICE_FISICA_I", "generic_index.txt")
exam_path = os.getenv("EXAMEN_1", "generic_exam.pdf")

if __name__ == "__main__":

    index = parse_index(index_path)
    print(index)
    for block, themes in index.items():
        print(f"Block: {block}")
        for theme, contents in themes.items():
            print(f"  Theme: {theme}")
            for content in contents:
                print(f"    Content: {content}")

    exam_text = pdf_to_text(exam_path)
    print(exam_text)