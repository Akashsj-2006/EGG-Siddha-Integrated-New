import serial
import csv
import os
import time
import json
from datetime import datetime
import json


import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from scipy.signal import butter
from scipy.signal import sosfiltfilt
from scipy.signal import resample_poly

# =====================================================
# USER SETTINGS
# =====================================================

PORT = "COM3"
BAUD = 115200

FS = 200
FS_NEW = 4

RECORD_TIME = 35 * 60

# RECORD_TIME = 60      # Testing

LOWCUT = 0.015
HIGHCUT = 0.15

SAVE_FOLDER = r"D:\Projects\EGG Web app\Recordsraw"

os.makedirs(SAVE_FOLDER, exist_ok=True)

# =====================================================
# STATUS FILE
# =====================================================

STATUS_FILE = "status.json"

STOP_FILE = "stop.flag"

# Remove old stop file
if os.path.exists(STOP_FILE):
    os.remove(STOP_FILE)

# Create initial status
status = {

    "recording": False,

    "processing": False,

    "completed": False,

    "samples": 0,

    "elapsed": 0,

    "remaining": RECORD_TIME

}

with open(STATUS_FILE, "w") as f:

    json.dump(status, f)

# =====================================================
# CREATE OUTPUT FILES
# =====================================================

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

raw_csv = os.path.join(

    SAVE_FOLDER,

    f"EGG_{timestamp}.csv"

)

processed_csv = os.path.join(

    SAVE_FOLDER,

    f"EGG_{timestamp}_Processed.csv"

)

figure_file = os.path.join(

    SAVE_FOLDER,

    f"EGG_{timestamp}_Plot.png"

)

print("=" * 60)

print("EGG DATA ACQUISITION")

print("=" * 60)

print("Raw CSV")

print(raw_csv)

print()

print("Processed CSV")

print(processed_csv)

print()

# =====================================================
# OPEN SERIAL PORT
# =====================================================

try:

    ser = serial.Serial(

        PORT,

        BAUD,

        timeout=1

    )

except Exception as e:

    print("Unable to open serial port")

    print(e)

    quit()

time.sleep(2)

ser.reset_input_buffer()

# =====================================================
# UPDATE STATUS
# =====================================================

status["recording"] = True

status["completed"] = False

status["processing"] = False

with open(STATUS_FILE, "w") as f:

    json.dump(status, f)

print()

print("Recording Started...")


# =====================================================
# START RECORDING
# =====================================================

# =====================================================
# START RECORDING
# =====================================================

print("Recording Started...")

samples = 0

start = time.time()

with open(raw_csv, "w", newline="") as csvfile:

    writer = csv.writer(csvfile)

    writer.writerow([

        "Time_s",

        "Voltage_mV"

    ])

    try:

        while True:

            # -----------------------------------------
            # STOP BUTTON
            # -----------------------------------------

            if os.path.exists(STOP_FILE):

                print()

                print("STOP button pressed")

                break

            # -----------------------------------------
            # TIMER
            # -----------------------------------------

            elapsed = time.time() - start

            remaining = max(

                0,

                int(RECORD_TIME - elapsed)

            )

            if elapsed >= RECORD_TIME:

                print()

                print("Recording Time Completed")

                break

            # -----------------------------------------
            # READ SERIAL
            # -----------------------------------------

            try:

                line = ser.readline().decode(

                    "utf-8",

                    errors="ignore"

                ).strip()

                if line == "":

                    continue

                voltage = float(line)

                writer.writerow([

                    round(elapsed,4),

                    voltage

                ])

                csvfile.flush()

                samples += 1

            except ValueError:

                continue

            # -----------------------------------------
            # UPDATE STATUS FILE
            # -----------------------------------------

            status = {

                "recording": True,

                "processing": False,

                "completed": False,

                "samples": samples,

                "elapsed": round(elapsed,1),

                "remaining": remaining

            }

            with open(

                STATUS_FILE,

                "w"

            ) as f:

                json.dump(

                    status,

                    f

                )

            # -----------------------------------------
            # TERMINAL DISPLAY
            # -----------------------------------------

            if samples % 100 == 0:

                print(

                    f"Samples : {samples:7d}"

                    f"   "

                    f"Elapsed : {elapsed:7.1f} s"

                    f"   "

                    f"Remaining : {remaining:5d} s"

                )

    except KeyboardInterrupt:

        print()

        print("Recording Interrupted")

# =====================================================
# CLOSE SERIAL
# =====================================================

ser.close()

# =====================================================
# UPDATE STATUS
# =====================================================

status = {

    "recording": False,

    "processing": True,

    "completed": False,

    "samples": samples,

    "elapsed": round(elapsed,1),

    "remaining": 0

}

with open(

    STATUS_FILE,

    "w"

) as f:

    json.dump(

        status,

        f

    )

print()

print("="*60)

print("Recording Completed")

print("="*60)

print()

print("Total Samples :", samples)

print()

print("Processing Signal...")

print()
print("="*60)
print("Recording Completed")
print("="*60)

print("Total Samples :",samples)

print("Raw CSV Saved")
print(raw_csv)
# =====================================================
# READ RAW CSV
# =====================================================

print()
print("="*60)
print("PROCESSING SIGNAL")
print("="*60)
# =====================================================
# UPDATE STATUS
# =====================================================

status = {

    "recording": False,

    "processing": True,

    "completed": False,

    "samples": samples,

    "elapsed": round(elapsed,1),

    "remaining": 0

}

with open(STATUS_FILE, "w") as f:

    json.dump(status, f)
data = pd.read_csv(raw_csv)

time_raw = data["Time_s"].values
signal_raw = data["Voltage_mV"].values


# =====================================================
# REMOVE NaN / Inf
# =====================================================

valid = np.isfinite(signal_raw)

signal_raw = signal_raw[valid]
time_raw = time_raw[valid]

print("Valid Samples :", len(signal_raw))


# =====================================================
# FIRST BANDPASS FILTER
# 0.015 - 0.15 Hz
# =====================================================

print("Applying First Bandpass Filter...")

sos1 = butter(
    N=4,
    Wn=[LOWCUT, HIGHCUT],
    btype='bandpass',
    fs=FS,
    output='sos'
)

filtered1 = sosfiltfilt(sos1, signal_raw)

print("First Filter Completed")


# =====================================================
# DOWNSAMPLE
# 200 Hz -> 4 Hz
# =====================================================

print("Downsampling 200 Hz -> 4 Hz")

factor = int(FS / FS_NEW)

filtered_ds = resample_poly(
    filtered1,
    up=1,
    down=factor
)

time_ds = np.arange(len(filtered_ds)) / FS_NEW

print("Downsample Completed")

print("Samples after Downsampling :", len(filtered_ds))


# =====================================================
# SECOND BANDPASS FILTER
# =====================================================

print("Applying Second Bandpass Filter...")

sos2 = butter(
    N=4,
    Wn=[LOWCUT, HIGHCUT],
    btype='bandpass',
    fs=FS_NEW,
    output='sos'
)

filtered_final = sosfiltfilt(
    sos2,
    filtered_ds
)

print("Second Filter Completed")


# =====================================================
# REMOVE NaN
# =====================================================

valid = np.isfinite(filtered_final)

filtered_final = filtered_final[valid]

time_ds = time_ds[valid]


# =====================================================
# SAVE PROCESSED CSV
# =====================================================

processed = pd.DataFrame({

    "Time_s": time_ds,

    "Voltage_mV": filtered_final

})

processed.to_csv(
    processed_csv,
    index=False
)

print()
print("="*60)
print("PROCESSING COMPLETED")
print("="*60)

print("Processed CSV Saved")

print(processed_csv)
# =====================================================
# PLOT RESULTS
# =====================================================

print()
print("="*60)
print("GENERATING PLOTS")
print("="*60)

plt.figure(figsize=(14,10))

# -----------------------------------------------------
# Raw Signal
# -----------------------------------------------------

plt.subplot(4,1,1)

plt.plot(
    time_raw,
    signal_raw,
    color='black',
    linewidth=0.8
)

plt.title("Raw EGG Signal (200 Hz)")
plt.xlabel("Time (s)")
plt.ylabel("Voltage (mV)")
plt.grid(True)

# -----------------------------------------------------
# First Filter
# -----------------------------------------------------

plt.subplot(4,1,2)

plt.plot(
    time_raw,
    filtered1,
    color='blue',
    linewidth=0.8
)

plt.title("Bandpass Filtered (0.015 - 0.15 Hz)")
plt.xlabel("Time (s)")
plt.ylabel("Voltage (mV)")
plt.grid(True)

# -----------------------------------------------------
# Downsampled
# -----------------------------------------------------

plt.subplot(4,1,3)

plt.plot(
    time_ds,
    filtered_ds,
    color='red',
    linewidth=1
)

plt.title("Downsampled Signal (4 Hz)")
plt.xlabel("Time (s)")
plt.ylabel("Voltage (mV)")
plt.grid(True)

# -----------------------------------------------------
# Final Processed
# -----------------------------------------------------

plt.subplot(4,1,4)

plt.plot(
    time_ds,
    filtered_final,
    color='green',
    linewidth=1
)

plt.title("Final Processed EGG Signal")
plt.xlabel("Time (s)")
plt.ylabel("Voltage (mV)")
plt.grid(True)

plt.tight_layout()

# =====================================================
# SAVE FIGURE
# =====================================================

figure_file = os.path.join(
    SAVE_FOLDER,
    f"EGG_{timestamp}_Plot.png"
)

plt.savefig(
    figure_file,
    dpi=300
)

plt.close()

print("Plot Saved")
print(figure_file)

# =====================================================
# SUMMARY
# =====================================================

print()
print("="*60)
print("PROCESS SUMMARY")
print("="*60)

print(f"Recording Time        : {RECORD_TIME} seconds")
print(f"Original Sampling     : {FS} Hz")
print(f"Final Sampling        : {FS_NEW} Hz")

print()

print(f"Raw Samples           : {len(signal_raw)}")
print(f"Processed Samples     : {len(filtered_final)}")

print()

print("Raw CSV")
print(raw_csv)

print()

print("Processed CSV")
print(processed_csv)

print()

print("Plot")
print(figure_file)

print()

print("="*60)
print("EGG Processing Completed Successfully")
print("="*60)
# =====================================================
# FINAL STATUS
# =====================================================

status = {

    "recording": False,

    "processing": False,

    "completed": True,

    "samples": samples,

    "elapsed": round(elapsed,1),

    "remaining": 0,

    "raw_csv": raw_csv,

    "processed_csv": processed_csv,

    "plot": figure_file

}

with open(STATUS_FILE, "w") as f:

    json.dump(status, f, indent=4)

# Remove stop flag for next recording

if os.path.exists(STOP_FILE):

    os.remove(STOP_FILE)

print()

print("Status Updated Successfully")
# =====================================================
# OPEN OUTPUT FOLDER
# =====================================================

