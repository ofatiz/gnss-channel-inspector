<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo/gnss_channel_inspector_wordmark_dark.svg">
    <img src="docs/logo/gnss_channel_inspector_wordmark.svg" alt="GNSS Channel Inspector logo" width="420">
  </picture>
</p>

# GNSS Channel Inspector v1.0

**GNSS Channel Inspector** is an open-source desktop program that counts, epoch by epoch, how many GNSS signals a receiver tracks. It reads RINEX 3.xx / 4.xx observation files and Android raw GNSS logs (GnssLogger), reports the counts per constellation, signal, center frequency and RF band, and draws publication-ready figures.

It was written to study the **tracking-channel limits of GNSS front-ends**, for example to compare smartphone chipsets with geodetic receivers. A limit shows up as a count that stops rising while more satellites are in view.

Author: Omer Faruk Atiz, Department of Geomatics Engineering, Necmettin Erbakan University, Konya, Türkiye  
Contact: oatiz@erbakan.edu.tr, or open an [issue](https://github.com/ofatiz/gnss-channel-inspector/issues) on this repository

<p align="center">
  <img src="docs/main_window.png" alt="Main window of GNSS Channel Inspector: file list, plot per RF band and statistics table" width="760">
</p>
<p align="center"><em>Main window with a processed file</em></p>

## What is counted

A **signal** is a band plus a tracking attribute, taken from the RINEX observation code: `C1C` → `1C`, `L5Q` → `5Q`, `C2W` → `2W`. Each satellite adds one count for every signal it is tracked on.

| Input | A signal counts as tracked when |
|---|---|
| **RINEX 3/4** | At least one of its pseudorange (C), carrier phase (L), Doppler (D) or signal strength (S) values is present, i.e. not blank and not zero |
| **Android raw log** | The phone reports a `Raw` record for it |

For example, if G05 has any of C1C/L1C/D1C/S1C and any of C5Q/L5Q/D5Q/S5Q, it adds **2** to that epoch.

- **Satellites:** every satellite in the file is counted. There is no elevation mask.
- **Systems** are reported by their RINEX letter: GPS (G), GLONASS (R), Galileo (E), BeiDou (C), QZSS (J), NavIC (I) and SBAS (S). BDS-2 and BDS-3 are not separated.
- **RINEX epochs:** only epochs with flag 0 are used.

### Android raw logs

The signal name is built from three fields of each `Raw` record:

| `ConstellationType` | `CarrierFrequencyHz` | `CodeType` | Signal |
|---|---|---|---|
| 1 (GPS) | 1176.45 MHz | Q | `G_5Q` |
| 3 (GLONASS) | 1592–1610 MHz (FDMA) | C | `R_1C` |
| 5 (BeiDou) | 1561.098 MHz | I | `C_2I` |
| 6 (Galileo) | 1575.42 MHz | C | `E_1C` |

- **Epoch times** are GPS time: `TimeNanos − (FullBiasNanos + BiasNanos)`, rounded to the millisecond.
- **Receiver name:** the phone model from the log header.
- **Missing fields:** if a log has no carrier frequency or code type, the usual signal of that system and band is assumed.

### Center frequencies and RF bands

| RF band | Range (MHz) | Center frequencies (MHz) and signals |
|---|---|---|
| L1 | 1559–1610 | 1575.42: GPS L1, Galileo E1, BDS B1C/B1A, QZSS L1, NavIC L1, SBAS L1 · 1561.098: BDS B1I · 1602 (FDMA): GLONASS G1 · 1600.995: GLONASS G1a |
| L2 | 1215–1260 | 1227.60: GPS L2, QZSS L2 · 1246 (FDMA): GLONASS G2 · 1248.06: GLONASS G2a |
| L5 | 1164–1215 | 1176.45: GPS L5, Galileo E5a, BDS B2a, QZSS L5, NavIC L5, SBAS L5 · 1191.795: Galileo E5, BDS B2 · 1202.025: GLONASS G3 · 1207.14: Galileo E5b, BDS B2I/B2b |
| L6 | 1260–1300 | 1278.75: Galileo E6, QZSS L6 · 1268.52: BDS B3 |
| S | 2483.5–2500 | 2492.028: NavIC S |

GLONASS G1 and G2 are FDMA signals, where each satellite has its own frequency, so they are kept in their own columns.

## Outputs

**Export** writes five files with the name you choose. They cover every processed file in the list.

| File | Content |
|---|---|
| `<name>.txt` | Number of satellites, total tracked signals and tracked signals per constellation |
| `<name>_PerSignal.txt` | Number of satellites tracking each signal (`G_1C`, `G_5Q`, `E_7Q`, …) |
| `<name>_PerFrequency.txt` | Tracked signals per center frequency, summed over constellations |
| `<name>_PerRFBand.txt` | Tracked signals per RF band |
| `<name>_Plots.pdf` | One figure with a statistics table per input file |

### Text reports

Each text report has one block per input file: the minimum, maximum and mean of every column, then one row per epoch. For example:

```
Statistics over 2880 epochs:
                          #Sats  #Signals      G      R      E      C      S
Min                          37       131     28     13     30     30      2
Max                          51       183     46     37     45     66      3
Mean                      43.24    155.01  36.66  25.34  43.18  47.75   2.08

Epoch                     #Sats  #Signals      G      R      E      C      S
2026-10-02 00:00:00.000      46       165     32     27     45     59      2
```

In every row, the counts per constellation, signal, frequency or band add up to `#Signals`.

### Figures

<p align="center">
  <img src="docs/example_figure.png" alt="Example figure: total and per-RF-band tracked signals of NICO00CYP, 2 Oct 2026" width="760">
</p>
<p align="center"><em>IGS station NICO00CYP (Leica GR50), 2 October 2026 (<a href="docs/example_Plots.pdf">PDF version</a>)</em></p>

- **Content:** the total number of tracked signals and the number per RF band. Dashed lines mark the minimum and maximum of the total.
- **Format:** vector graphics, 17.4 cm wide (a double-column journal page), with embedded TrueType fonts and the color-blind-safe Okabe-Ito palette.
- **Data gaps:** lines break where epochs are missing.

## Getting started

### Requirements

* Windows 10 or later (64-bit), Linux or macOS. The program has been tested on Windows only.
* [Conda](https://docs.conda.io/) (Miniconda or Anaconda)

Python 3.13 and the dependencies (PySide6, Matplotlib, NumPy) are installed in the steps below.

### Installation

1. **Download the program.** On the repository page, choose *Code › Download ZIP* and extract it, or clone the repository:

   ```bash
   git clone https://github.com/ofatiz/gnss-channel-inspector.git
   ```

2. **Create the environment.** In a terminal, go to the folder that contains `environment.yml` and run:

   ```bash
   conda env create -f environment.yml
   conda activate gnss-channel-inspector
   ```

3. **Install the program** from the same folder:

   ```bash
   pip install -e .
   ```

   The program runs from this folder, so keep it after the installation.

### Running

```bash
conda activate gnss-channel-inspector
gnss-channel-inspector
```

### Updating

Replace the files in the program folder with the new version (or run `git pull`), then run `pip install -e .` again in the activated environment.

### Uninstallation

1. Remove the environment, which also removes the program and its dependencies:

   ```bash
   conda deactivate
   conda env remove -n gnss-channel-inspector
   ```

   If you installed the program into another environment, run `pip uninstall gnss-channel-inspector` there instead.

2. Delete the program folder.

The program keeps no settings files. Reports you exported stay where you saved them.

### Usage

1. **Add files.** Drag files or whole folders onto the window, or use **Add files** and **Add folder**. Folders are searched with their subfolders. **Remove** and **Clear** edit the list.
2. **Process** the files (F5). Up to four files are processed at the same time. The list shows the progress of each file, and **Stop** cancels the rest.
3. **Review the results.** Click a finished file to see its plot and statistics. The tabs switch between **RF band**, **Center frequency**, **Signal** and **Constellation**, and the buttons below the plot zoom, pan and save it.
4. **Export** the reports and figures (Ctrl+S).

| Input | File names |
|---|---|
| RINEX 3.xx / 4.xx observation file, uncompressed | `*.rnx`, `*.yyO` |
| Android raw log with `Raw` records | `*.txt`, `*.csv`, `*.log` |

## Notes

* **Not supported:** RINEX 2, Hatanaka-compressed (`.crx`, `.yyD`), gzip and zip files. Convert or extract them first.
* **Raw log or RINEX:** for a phone, prefer the raw log. RINEX files converted from it can lack measurements the phone reported. In our tests, GnssLogger's own RINEX export left out NavIC and measurements that were not fully tracked. Converters may also name signals differently, for example `1D` instead of `1P` for BeiDou B1C.
* **Tracked, not usable:** a count includes every reported signal, also weak ones or ones without a valid pseudorange.
* **Overlong RINEX values:** some converters write values wider than the 14-character field, such as a carrier phase of `-4297678484.397`, which shifts the rest of the line. The program detects this and reads the following values correctly.
* **Intel MKL on Windows:** the program sets `MKL_THREADING_LAYER=SEQUENTIAL` at start-up, because the default setting crashes NumPy on some computers. If you set this variable yourself, your value is kept.

## Citation

If you use GNSS Channel Inspector in your work, please cite:

> Atiz, O. F. (2026). GNSS Channel Inspector (Version 1.0) [Software]. https://github.com/ofatiz/gnss-channel-inspector

## License

MIT, see [LICENSE](LICENSE).
