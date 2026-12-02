"""
List every COM parameter WITec Control exposes, to a text file next to this script.

Needs no write access and moves nothing. Used to look for a setting that stops a
line scan from storing its spectra in the Project Manager: the SDK has none, but
WITec Control may. Search the output for SequencerScanLine, Store, Data| or
LineScan.
"""

from pathlib import Path

from WITecSDK import WITecControl
from WITecSDK.Parameters import COMParameters

OUT = Path(__file__).with_name("witec_parameters.txt")

wc = WITecControl()
try:
    wc.ParameterNameGetter.WriteParameterNamesToFile(str(OUT))
    print(f"Wrote {OUT}")
finally:
    COMParameters.AllParams.clear()
    del wc
