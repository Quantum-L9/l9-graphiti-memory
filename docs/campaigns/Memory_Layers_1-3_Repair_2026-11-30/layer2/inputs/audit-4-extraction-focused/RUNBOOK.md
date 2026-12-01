# Reproduce (non-mutating)
```
git clone https://github.com/Quantum-L9/l9-graphiti-memory gm && cd gm
git checkout 16491abad7e52f7d84f5a97c56101c314750d7cc
python -m venv .venv && .venv/bin/pip install -e . pytest
.venv/bin/python <pack>/repro_line_coordinates.py   # exit 1 = defect reproduced
cp -r . ../scratch && cd ../scratch   # keep the audited checkout clean
cp <pack>/test_l2_ext_*.py <pack>/reference_offset_extractor.py tests/unit/
.venv/bin/python -m pytest -q -s -W ignore tests/unit/test_l2_ext_*.py
```
Expected at 16491ab: line_coordinates 6 failed; reidentification 2 passed; sqlite_probe prints (2, 2); assertion_grounding 3 failed.
After a correct fix, line_coordinates and assertion_grounding must pass. The reidentification test is expected to FAIL unless the fix also deals with existing distill idempotency keys.
