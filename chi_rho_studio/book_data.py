CANONICAL_BOOKS = [
    ("GEN", "Genesis"), ("EXO", "Exodus"), ("LEV", "Leviticus"),
    ("NUM", "Numbers"), ("DEU", "Deuteronomy"), ("JOS", "Joshua"),
    ("JDG", "Judges"), ("RUT", "Ruth"), ("1SA", "1 Samuel"),
    ("2SA", "2 Samuel"), ("1KI", "1 Kings"), ("2KI", "2 Kings"),
    ("1CH", "1 Chronicles"), ("2CH", "2 Chronicles"), ("EZR", "Ezra"),
    ("NEH", "Nehemiah"), ("EST", "Esther"), ("JOB", "Job"),
    ("PSA", "Psalms"), ("PRO", "Proverbs"), ("ECC", "Ecclesiastes"),
    ("SNG", "Song of Solomon"), ("ISA", "Isaiah"), ("JER", "Jeremiah"),
    ("LAM", "Lamentations"), ("EZK", "Ezekiel"), ("DAN", "Daniel"),
    ("HOS", "Hosea"), ("JOL", "Joel"), ("AMO", "Amos"),
    ("OBA", "Obadiah"), ("JON", "Jonah"), ("MIC", "Micah"),
    ("NAM", "Nahum"), ("HAB", "Habakkuk"), ("ZEP", "Zephaniah"),
    ("HAG", "Haggai"), ("ZEC", "Zechariah"), ("MAL", "Malachi"),
    ("MAT", "Matthew"), ("MRK", "Mark"), ("LUK", "Luke"),
    ("JHN", "John"), ("ACT", "Acts"), ("ROM", "Romans"),
    ("1CO", "1 Corinthians"), ("2CO", "2 Corinthians"),
    ("GAL", "Galatians"), ("EPH", "Ephesians"), ("PHP", "Philippians"),
    ("COL", "Colossians"), ("1TH", "1 Thessalonians"),
    ("2TH", "2 Thessalonians"), ("1TI", "1 Timothy"),
    ("2TI", "2 Timothy"), ("TIT", "Titus"), ("PHM", "Philemon"),
    ("HEB", "Hebrews"), ("JAS", "James"), ("1PE", "1 Peter"),
    ("2PE", "2 Peter"), ("1JN", "1 John"), ("2JN", "2 John"),
    ("3JN", "3 John"), ("JUD", "Jude"), ("REV", "Revelation")
]

BOOK_CODE_TO_NAME = dict(CANONICAL_BOOKS)
BOOK_NAME_TO_CODE = {name: code for code, name in CANONICAL_BOOKS}
BOOK_ORDER = {code: index + 1 for index, (code, _) in enumerate(CANONICAL_BOOKS)}

BOOK_ALIASES = {
    "Psalm": "Psalms",
    "Ps": "Psalms",
    "Psa": "Psalms",
    "Song": "Song of Solomon",
    "Song of Songs": "Song of Solomon",
    "SOS": "Song of Solomon",
    "Canticles": "Song of Solomon",
    "Mk": "Mark",
    "Mrk": "Mark",
    "Lk": "Luke",
    "Jn": "John",
    "Jhn": "John",
    "1 Jn": "1 John",
    "2 Jn": "2 John",
    "3 Jn": "3 John",
    "Jas": "James",
    "Php": "Philippians",
    "Phm": "Philemon",
    "1 Cor": "1 Corinthians",
    "2 Cor": "2 Corinthians",
}


# Stable canonical sets are used only for Biblical Source Texts routing.
# Installed translations are free to contain any valid USFM book IDs and
# define their own visible names and ordering.
OLD_TESTAMENT_BOOK_CODES = frozenset(code for code, _name in CANONICAL_BOOKS[:39])
NEW_TESTAMENT_BOOK_CODES = frozenset(code for code, _name in CANONICAL_BOOKS[39:])
