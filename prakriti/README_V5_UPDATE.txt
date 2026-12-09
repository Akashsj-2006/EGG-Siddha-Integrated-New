# Prakriti V5 — Patient-linked testing and training-data acquisition

## Workflows

### 1. Data Acquisition (training data)
- Select or register a patient.
- Start a new acquisition session.
- Capture/upload exactly three original images: Palmar, Dorsal and Lateral.
- No background removal, segmentation, feature extraction or model prediction is applied.
- Select **Save training session** to persist the raw images under:
  `training_data/<PATIENT_ID>_<PATIENT_NAME>/<SESSION_ID>/`
- Each saved session contains the three original view images and `metadata.json`.
- Repeated acquisition sessions are retained in separate session folders.

### 2. Single-image testing
- Select a registered patient in the Single Image Test page.
- Use the live Raspberry Pi camera preview, zoom slider and Capture & Test, or upload one image.
- The backend performs automatic foreground extraction and full-forearm cropping only for this testing workflow.
- V5 KNN classifiers produce Vatham, Pitham and Kapham outputs.
- The result includes dietary guidance and a downloadable PDF report linked to the selected patient.
- Test records are retained in SQLite and appear in patient history.

## Installation
1. Back up the existing Raspberry Pi project.
2. Copy the contents of this package into the project root, preserving the existing `camera_manager.py` and database.
3. Put `siddha_prakriti_knn_v5.joblib` and `model_configuration.json` in `models/`.
4. Activate your project virtual environment and install:
   `pip install -r requirements.txt`
5. Start:
   `uvicorn main:app --host 0.0.0.0 --port 8000`

## Dataset export
- The Pi stores raw acquisition sessions in `training_data/`.
- In Manage Patients, download the full dataset ZIP or the selected patient's dataset ZIP.
- ZIP structure retains patient ID/name and session subfolders.

## Notes
- Background removal is intentionally disabled for Data Acquisition.
- The single-image testing crop differs from manually annotated training ROIs. Evaluate on held-out images before relying on results.
- This is a research prototype, not a medical diagnosis.
- Preserve your existing `prakriti_records.sqlite3` when updating the application.
