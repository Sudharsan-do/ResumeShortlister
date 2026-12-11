import argparse

from rank.jd_extract import extract_jd


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract structured JD content from a Word document.")
    parser.add_argument("--docx", required=True, help="Path to the job description .docx file")
    parser.add_argument("--out", default="data/jd.json", help="Path to write the extracted JD JSON")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = extract_jd(args.docx, args.out)
    print(f"Extracted {len(result['sections'])} sections → {args.out}")


if __name__ == "__main__":
    main()
