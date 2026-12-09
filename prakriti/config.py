from pathlib import Path
BASE_DIR=Path(__file__).resolve().parent
STATIC_DIR=BASE_DIR/'static'
MODELS_DIR=BASE_DIR/'models'
CAPTURES_DIR=BASE_DIR/'captures'
DATABASE_PATH=BASE_DIR/'prakriti_records.sqlite3'
EXPECTED_MODEL_FILES=['siddha_prakriti_knn_v5.joblib']
IMAGE_SUFFIXES={'.jpg','.jpeg','.png','.webp','.bmp'}
MAX_SESSION_IMAGES=3
VALID_IMAGE_TYPES={'palmar','dorsal','lateral'}
CAMERA_WIDTH=1280; CAMERA_HEIGHT=720; CAMERA_FORMAT='RGB888'
DEFAULT_CAMERA_ZOOM=1.5; MIN_CAMERA_ZOOM=1.0; MAX_CAMERA_ZOOM=3.0
PREVIEW_WIDTH=960; PREVIEW_JPEG_QUALITY=70; CAPTURE_JPEG_QUALITY=95; PREVIEW_INTERVAL_SECONDS=.08

# Independent single-image testing (does not create a patient assessment)
SINGLE_TEST_DIR=CAPTURES_DIR/'single_test'
SINGLE_IMAGE_TEST_ENABLED=True
MODEL_IMAGE_SIZE=224

# Persistent raw training dataset (no background removal or inference)
TRAINING_DATA_DIR=BASE_DIR/'training_data'
TRAINING_DATA_DIR.mkdir(parents=True, exist_ok=True)
