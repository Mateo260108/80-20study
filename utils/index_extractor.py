from pathlib import Path


def parse_index(file_path):
    index = {}
    current_block = None
    current_theme = None
    current_contents = []

    def save_theme():
        if current_block is not None and current_theme is not None:
            index[current_block][current_theme] = current_contents.copy()

    with Path(file_path).open("r", encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if not line:
                continue

            if line.startswith("#"):
                save_theme()
                current_theme = None
                current_contents.clear()

                current_block = line.lstrip("#").strip()
                index.setdefault(current_block, {})
                continue

            dot_idx = line.find(".")
            if dot_idx != -1 and line[:dot_idx].isdigit():
                title = line[dot_idx + 1 :].strip()
                if title and title == title.upper():
                    save_theme()
                    if current_block is None:
                        current_block = "Unassigned"
                        index.setdefault(current_block, {})
                    current_theme = line
                    current_contents.clear()
                    continue

            if current_theme is not None:
                current_contents.append(line)

    save_theme()
    return index