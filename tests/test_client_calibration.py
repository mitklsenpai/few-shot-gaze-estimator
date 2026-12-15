"""Check the browser's ridge mapping against the existing API implementation."""
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src/api'))
from main import Target, VERSION, calibrate


@pytest.mark.parametrize('count',[5,9])
@pytest.mark.parametrize('iris',[True,False])
def test_matches_api(count,iris):
    points = [Target(x=x,y=y,features=[x*.2+y*.01, y*.13-x*.03,
              x*.05 if iris else 0, y*.06 if iris else 0])
              for x in (.08,.5,.92) for y in (.08,.5,.92)]
    if count==5:
        points=points[::2]
    ref=calibrate(points)
    script="""
      import {calibrate} from './src/frontend/calibration.js'
      import fs from 'node:fs'
      const {points,model}=JSON.parse(fs.readFileSync(0,'utf8'))
      console.log(JSON.stringify(calibrate(points,model)))
    """
    out=subprocess.run(['node','--input-type=module','-e',script],cwd=ROOT,check=True,text=True,
        input=json.dumps(dict(points=[p.model_dump() for p in points],model=VERSION)),capture_output=True)
    actual=json.loads(out.stdout)
    assert ref.keys()==actual.keys() and actual['model']==VERSION
    for k in ref.keys()-{'model'}:
        np.testing.assert_allclose(actual[k],ref[k],atol=1e-10,rtol=1e-10)
