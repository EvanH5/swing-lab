# logger

The Mac-side programs that talk to the club and save what it sends. The Swing Lab website (`web/`) uses
them for recording, so a session saved from the website and one saved from the command line are identical.

| File | What it does |
|---|---|
| `session_logger.py` | Records a session over USB from either prototype. Saves each swing report and static test into `data/raw/<session>/` (`swings.csv`, `swing_NN.csv`, `raw_NN.csv` for v2, `statics.csv`, `serial.log`). |
| `ble_logger.py` | Records a session from the v2 club over Bluetooth: finds the club, sets its clock and club settings, downloads every stored swing, checks its CRC, saves it with `session_logger.py`, and only then tells the club it can free the space. A dropped connection resumes with only the missing pieces. |
| `swing_record.py` | Reads a stored v2 swing record: puts the Bluetooth pieces back together, checks the CRC and decodes the summary and the raw rows. |
| `board_link.py` | The board connection the website uses, and detection of which prototype is plugged in (v1 answers with ID 0x68, v2 with 0x73 and its firmware name). |
| `stream_logger.py` | Saves the v1 raw stream mode (every axis at 1,000 samples per second) to one CSV. |
| `project_paths.py` | Where the data folder is (this repository's `data/` by default). |
| `requirements.txt` | `pyserial` for USB, `bleak` for Bluetooth. |

```sh
pip3 install -r logger/requirements.txt
python3 logger/session_logger.py /dev/cu.usbmodem101 --club 7iron --notes "bench"
python3 logger/ble_logger.py --club 7iron
```
While a session runs: `:note ...` adds a note, `n` runs a static test, `q` finishes.
