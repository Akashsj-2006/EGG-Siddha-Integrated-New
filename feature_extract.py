import os

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

from scipy.stats import skew, kurtosis, entropy
from scipy.signal import butter, sosfiltfilt, resample_poly, welch


# ============================================================
# SAMPLING CONFIGURATION
# ============================================================

FS_RAW = 200
FS = 4

LOWCUT = 0.015
HIGHCUT = 0.15


# ============================================================
# BANDPASS FILTER
# ============================================================

def _filter(signal, lowcut, highcut, fs):

    signal = np.asarray(
        signal,
        dtype=float
    )

    sos = butter(
        4,
        [lowcut, highcut],
        btype="bandpass",
        fs=fs,
        output="sos"
    )

    return sosfiltfilt(
        sos,
        signal
    )


# ============================================================
# FEATURE EXTRACTION
# ============================================================

def _features(signal):

    signal = np.asarray(
        signal,
        dtype=float
    )

    time = (
        np.arange(len(signal))
        / FS
    )


    # --------------------------------------------------------
    # TIME DOMAIN
    # --------------------------------------------------------

    mean_value = np.mean(signal)

    median_value = np.median(signal)

    maximum = np.max(signal)

    minimum = np.min(signal)

    ptp = np.ptp(signal)

    std = np.std(signal)

    variance = np.var(signal)

    rms = np.sqrt(
        np.mean(signal ** 2)
    )

    mean_abs = np.mean(
        np.abs(signal)
    )

    energy = np.sum(
        signal ** 2
    )

    power = np.mean(
        signal ** 2
    )

    signal_area = np.trapezoid(
        signal,
        time
    )

    iqr = (
        np.percentile(signal, 75)
        -
        np.percentile(signal, 25)
    )


    # --------------------------------------------------------
    # FFT
    # --------------------------------------------------------

    fft_values = np.fft.rfft(
        signal
    )

    fft_magnitude = np.abs(
        fft_values
    )

    frequency_hz = np.fft.rfftfreq(
        len(signal),
        d=1 / FS
    )

    frequency_cpm = (
        frequency_hz * 60
    )


    if len(fft_magnitude) > 1:

        dominant_index = (
            np.argmax(
                fft_magnitude[1:]
            ) + 1
        )

    else:

        dominant_index = 0


    dominant_hz = (
        frequency_hz[
            dominant_index
        ]
    )

    dominant_cpm = (
        frequency_cpm[
            dominant_index
        ]
    )


    # --------------------------------------------------------
    # POWER SPECTRAL DENSITY
    # --------------------------------------------------------

    f_psd, psd = welch(

        signal,

        fs=FS,

        window="hann",

        nperseg=min(
            256,
            len(signal)
        ),

        scaling="density"
    )


    psd_cpm = (
        f_psd * 60
    )


    # --------------------------------------------------------
    # BAND POWER
    # --------------------------------------------------------

    def band_power(
        low,
        high
    ):

        mask = (
            (psd_cpm >= low)
            &
            (psd_cpm <= high)
        )


        if np.any(mask):

            return float(
                np.trapezoid(
                    psd[mask],
                    psd_cpm[mask]
                )
            )

        return 0.0


    # --------------------------------------------------------
    # RHYTHM CLASSIFICATION
    # --------------------------------------------------------

    if dominant_cpm < 2.5:

        rhythm = "Bradygastria"

    elif dominant_cpm <= 3.75:

        rhythm = "Normogastria"

    elif dominant_cpm <= 9:

        rhythm = "Tachygastria"

    else:

        rhythm = "Out_of_Range"


    # --------------------------------------------------------
    # HJORTH PARAMETERS
    # --------------------------------------------------------

    psd_norm = (
        psd /
        (np.sum(psd) + 1e-12)
    )


    dx = np.diff(signal)

    ddx = np.diff(dx)


    activity = np.var(
        signal
    )


    mobility = np.sqrt(
        np.var(dx)
        /
        (activity + 1e-12)
    )


    complexity = (

        np.sqrt(
            np.var(ddx)
            /
            (
                np.var(dx)
                +
                1e-12
            )
        )

        /

        (
            mobility
            +
            1e-12
        )
    )


    # --------------------------------------------------------
    # SHANNON ENTROPY
    # --------------------------------------------------------

    hist, _ = np.histogram(
        signal,
        bins=100,
        density=True
    )

    hist = (
        hist + 1e-12
    )

    hist = (
        hist /
        np.sum(hist)
    )


    # --------------------------------------------------------
    # RETURN FEATURES
    # --------------------------------------------------------

    return {

        "Mean":
            float(mean_value),

        "Median":
            float(median_value),

        "Maximum":
            float(maximum),

        "Minimum":
            float(minimum),

        "Peak_to_Peak":
            float(ptp),

        "Standard_Deviation":
            float(std),

        "Variance":
            float(variance),

        "RMS":
            float(rms),

        "Mean_Absolute":
            float(mean_abs),

        "Energy":
            float(energy),

        "Power":
            float(power),

        "Signal_Length":
            int(len(signal)),

        "Signal_Sum":
            float(np.sum(signal)),

        "Signal_Area":
            float(signal_area),

        "Signal_Range":
            float(
                maximum - minimum
            ),

        "IQR":
            float(iqr),

        "Coefficient_of_Variation":
            float(
                std /
                (
                    mean_value
                    +
                    1e-12
                )
            ),

        "Crest_Factor":
            float(
                maximum /
                (
                    rms
                    +
                    1e-12
                )
            ),

        "Shape_Factor":
            float(
                rms /
                (
                    mean_abs
                    +
                    1e-12
                )
            ),

        "Impulse_Factor":
            float(
                maximum /
                (
                    mean_abs
                    +
                    1e-12
                )
            ),

        "Skewness":
            float(
                skew(signal)
            ),

        "Kurtosis":
            float(
                kurtosis(signal)
            ),

        "Dominant_Frequency_CPM":
            float(dominant_cpm),

        "Dominant_Frequency_Hz":
            float(dominant_hz),

        "Dominant_FFT_Amplitude":
            float(
                fft_magnitude[
                    dominant_index
                ]
            ),

        "Dominant_PSD_Power":
            float(
                np.max(psd)
            ),

        "Total_Power":
            float(
                np.sum(psd)
            ),

        "Mean_Power":
            float(
                np.mean(psd)
            ),

        "Bradygastria_Band_Power":
            band_power(
                1.0,
                2.5
            ),

        "Normogastria_Band_Power":
            band_power(
                2.5,
                3.75
            ),

        "Tachygastria_Band_Power":
            band_power(
                3.75,
                9.0
            ),

        "Spectral_Entropy":
            float(
                entropy(
                    psd_norm,
                    base=2
                )
            ),

        "Hjorth_Activity":
            float(activity),

        "Hjorth_Mobility":
            float(mobility),

        "Hjorth_Complexity":
            float(complexity),

        "Shannon_Entropy":
            float(
                entropy(
                    hist,
                    base=2
                )
            ),

        "Detected_Rhythm":
            rhythm
    }, frequency_cpm, fft_magnitude, psd_cpm, psd


# ============================================================
# SIGNAL ANALYSIS
# ============================================================

def analyze_signal(
    input_file,
    output_dir,
    already_processed=False
):

    os.makedirs(
        output_dir,
        exist_ok=True
    )


    # --------------------------------------------------------
    # READ CSV
    # --------------------------------------------------------

    try:

        data = pd.read_csv(
            input_file
        )

    except Exception as e:

        raise ValueError(
            f"Unable to read CSV file: {e}"
        )


    # --------------------------------------------------------
    # CLEAN COLUMN NAMES
    # --------------------------------------------------------

    data.columns = (

        data.columns

        .astype(str)

        .str.replace(
            "\ufeff",
            "",
            regex=False
        )

        .str.strip()
    )


    # --------------------------------------------------------
    # FIND VOLTAGE COLUMN
    # --------------------------------------------------------

    if "Voltage_mV" not in data.columns:

        voltage_column = None


        for col in data.columns:

            cleaned = (

                col.lower()

                .replace(
                    " ",
                    ""
                )

                .replace(
                    "_",
                    ""
                )
            )


            if cleaned in [
                "voltagemv",
                "voltage",
                "signal",
                "value"
            ]:

                voltage_column = col

                break


        if voltage_column is None:

            raise ValueError(

                "CSV must contain a "
                "Voltage_mV column. "

                f"Columns found: "
                f"{list(data.columns)}"
            )


        data["Voltage_mV"] = (
            data[voltage_column]
        )


    # --------------------------------------------------------
    # CONVERT TO NUMERIC
    # --------------------------------------------------------

    data["Voltage_mV"] = pd.to_numeric(
        data["Voltage_mV"],
        errors="coerce"
    )


    # Remove invalid values

    data = data.dropna(
        subset=["Voltage_mV"]
    )


    raw = data[
        "Voltage_mV"
    ].to_numpy(
        dtype=float
    )


    # --------------------------------------------------------
    # VALIDATE
    # --------------------------------------------------------

    sample_count = len(raw)


    print("=" * 60)

    print(
        "FEATURE EXTRACTION DEBUG"
    )

    print("=" * 60)

    print(
        "Input file:",
        input_file
    )

    print(
        "Columns:",
        list(data.columns)
    )

    print(
        "Valid samples:",
        sample_count
    )

    print(
        "Already processed:",
        already_processed
    )


    if sample_count > 0:

        print(
            "First 5 samples:"
        )

        print(
            raw[:5]
        )


        print(
            "Last 5 samples:"
        )

        print(
            raw[-5:]
        )


    print("=" * 60)


    # --------------------------------------------------------
    # IMPORTANT:
    # EGG FEATURE EXTRACTION NEEDS ENOUGH DATA
    #
    # At 4 Hz:
    # 100 samples = 25 seconds
    # 240 samples = 60 seconds
    # --------------------------------------------------------

    MIN_SAMPLES = 100


    if sample_count < MIN_SAMPLES:

        raise ValueError(

            f"Not enough valid samples "
            f"for EGG analysis. "

            f"Only {sample_count} "
            f"valid samples were found. "

            f"At least {MIN_SAMPLES} "
            f"samples are required "
            f"(25 seconds at 4 Hz). "
            f"Please upload a longer "
            f"processed EGG CSV."
        )


    # --------------------------------------------------------
    # RAW / PROCESSED HANDLING
    # --------------------------------------------------------

    if already_processed:

        # Uploaded file is already 4 Hz.

        processed = raw


    else:

        # Original recording is 200 Hz.

        filtered = _filter(

            raw,

            LOWCUT,

            HIGHCUT,

            FS_RAW
        )


        # 200 Hz -> 4 Hz

        processed = resample_poly(

            filtered,

            up=1,

            down=50
        )


        # Filter again at 4 Hz

        processed = _filter(

            processed,

            LOWCUT,

            HIGHCUT,

            FS
        )


    # --------------------------------------------------------
    # REMOVE INVALID VALUES
    # --------------------------------------------------------

    processed = np.asarray(
        processed,
        dtype=float
    )


    processed = processed[
        np.isfinite(processed)
    ]


    if len(processed) < MIN_SAMPLES:

        raise ValueError(

            f"Not enough processed "
            f"samples for EGG analysis. "

            f"Only {len(processed)} "
            f"samples remain."
        )


    # --------------------------------------------------------
    # SAVE PROCESSED CSV
    # --------------------------------------------------------

    base_name = os.path.splitext(

        os.path.basename(
            input_file
        )
    )[0]


    processed_path = os.path.join(

        output_dir,

        base_name +
        "_Processed_4Hz.csv"
    )


    pd.DataFrame({

        "Time_s":

            np.arange(
                len(processed)
            ) / FS,

        "Voltage_mV":

            processed

    }).to_csv(

        processed_path,

        index=False
    )


    # --------------------------------------------------------
    # EXTRACT FEATURES
    # --------------------------------------------------------

    (
        features,
        freq_cpm,
        fft_mag,
        psd_cpm,
        psd
    ) = _features(
        processed
    )


    # --------------------------------------------------------
    # SAVE FEATURES
    # --------------------------------------------------------

    feature_csv = os.path.join(

        output_dir,

        base_name +
        "_features.csv"
    )


    pd.DataFrame(
        [features]
    ).to_csv(

        feature_csv,

        index=False
    )


    # --------------------------------------------------------
    # RETURN
    # --------------------------------------------------------

    return {

        "features":
            features,

        "processed":
            processed,

        "processed_path":
            processed_path,

        "feature_csv":
            feature_csv,

        "freq_cpm":
            freq_cpm,

        "fft_mag":
            fft_mag,

        "psd_cpm":
            psd_cpm,

        "psd":
            psd
    }


# ============================================================
# CREATE PLOTS
# ============================================================

def create_plots(
    result,
    output_dir,
    filename
):

    os.makedirs(
        output_dir,
        exist_ok=True
    )


    base = os.path.splitext(
        os.path.basename(filename)
    )[0]


    signal_path = os.path.join(
        output_dir,
        base +
        "_Processed_Signal.png"
    )


    fft_path = os.path.join(
        output_dir,
        base +
        "_FFT_CPM.png"
    )


    psd_path = os.path.join(
        output_dir,
        base +
        "_PSD_CPM.png"
    )


    hist_path = os.path.join(
        output_dir,
        base +
        "_Histogram.png"
    )


    signal = result[
        "processed"
    ]


    time = (
        np.arange(
            len(signal)
        ) / FS
    )


    # ========================================================
    # PROCESSED SIGNAL
    # ========================================================

    plt.figure(
        figsize=(12, 4)
    )

    plt.plot(
        time,
        signal
    )

    plt.title(
        "Processed EGG Signal"
    )

    plt.xlabel(
        "Time (s)"
    )

    plt.ylabel(
        "Voltage (mV)"
    )

    plt.grid(True)

    plt.tight_layout()

    plt.savefig(
        signal_path,
        dpi=180
    )

    plt.close()


    # ========================================================
    # FFT
    # ========================================================

    plt.figure(
        figsize=(12, 4)
    )

    plt.plot(
        result["freq_cpm"],
        result["fft_mag"]
    )

    plt.xlim(
        0,
        10
    )

    plt.title(
        "FFT Spectrum"
    )

    plt.xlabel(
        "Frequency (CPM)"
    )

    plt.ylabel(
        "Magnitude"
    )

    plt.grid(True)

    plt.tight_layout()

    plt.savefig(
        fft_path,
        dpi=180
    )

    plt.close()


    # ========================================================
    # PSD
    # ========================================================

    plt.figure(
        figsize=(12, 4)
    )

    plt.semilogy(
        result["psd_cpm"],
        result["psd"]
    )

    plt.xlim(
        0,
        10
    )

    plt.title(
        "Power Spectral Density"
    )

    plt.xlabel(
        "Frequency (CPM)"
    )

    plt.ylabel(
        "PSD"
    )

    plt.grid(True)

    plt.tight_layout()

    plt.savefig(
        psd_path,
        dpi=180
    )

    plt.close()


    # ========================================================
    # HISTOGRAM
    # ========================================================

    plt.figure(
        figsize=(8, 4)
    )

    plt.hist(
        signal,
        bins=50,
        edgecolor="black"
    )

    plt.title(
        "Signal Histogram"
    )

    plt.xlabel(
        "Voltage (mV)"
    )

    plt.ylabel(
        "Count"
    )

    plt.grid(True)

    plt.tight_layout()

    plt.savefig(
        hist_path,
        dpi=180
    )

    plt.close()


    # Return ALL plot paths

    return {

        "signal":
            signal_path,

        "fft":
            fft_path,

        "psd":
            psd_path,

        "histogram":
            hist_path
    }