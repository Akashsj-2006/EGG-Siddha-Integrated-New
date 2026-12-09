V5 SINGLE-IMAGE TEST UI REFINEMENT

Changes in this update:
- Single-image testing now has the same patient entry flow as data acquisition:
  choose an existing patient or register a new patient.
- Testing patient registration uses the shared /api/patients endpoint and does not start a three-view acquisition session.
- The single-image test camera preview uses the same camera presentation, placeholder, aspect ratio, zoom controls, and capture styling as data acquisition.
- Single-image inference results show only one dominant Prakriti classification.
- Dietary guidance is displayed in a separate, clearly structured section.
- The single-image PDF report now emphasizes the dominant Prakriti and presents dietary guidance in a separate table; individual classifier score rows are omitted.
- Data acquisition remains unchanged: Palmar, Dorsal, Lateral; original images; no background removal.

Install:
Replace main.py and the static/ directory with the versions in this package.
No database reset is required. Keep the existing models/, captures/, training_data/, and prakriti_records.sqlite3.
Restart FastAPI after replacing the files.
