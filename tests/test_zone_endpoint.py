"""Runs the Java simulator in an isolated directory; no reader or GCP required."""
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
from urllib.request import urlopen, Request
from urllib.parse import urlencode
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parents[1]

class ZoneEndpointTests(unittest.TestCase):
    def test_single_source_and_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            work=Path(directory)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            (work/'config.properties').write_text((ROOT/'config.properties').read_text()+f'\nweb.host=127.0.0.1\nweb.port={port}\n')
            def start():
                process=subprocess.Popen(['java','-cp',str(ROOT/'out-linux'),'fx9600demo.Main','--sim'],cwd=work,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                for _ in range(50):
                    try: request('/api/zones');return process
                    except OSError:time.sleep(.05)
                process.terminate();process.wait();self.fail('Server failed to start')
            def request(path,post=False):
                with urlopen(Request(f'http://127.0.0.1:{port}'+path,method='POST' if post else 'GET'),timeout=3) as r:return json.load(r)
            def config(zone,minimum=-100,window=30):
                return dict(windowSec=window,**{f'zone{a}':zone for a in range(1,9)},**{f'min{a}':minimum for a in range(1,9)})
            process=start()
            try:
                self.assertFalse(request('/api/zones')['configured'])
                request('/api/zones?'+urlencode(config(2)),True)
                request('/api/start?csv=0',True);time.sleep(.3)
                data=request('/api/tags');self.assertTrue(data['tags'])
                self.assertTrue(all(t['zoneInfo']['zone']==2 for t in data['tags']))
                request('/api/zones?'+urlencode(config(3)),True)
                self.assertTrue(all(t['zoneInfo']['zone']==3 for t in request('/api/tags')['tags']))
                request('/api/zones?'+urlencode(config(3,0)),True)
                self.assertTrue(all(t['zoneInfo'] is None for t in request('/api/tags')['tags']))
                request('/api/stop',True)
                request('/api/zones?'+urlencode(config(3,window=.001)),True);time.sleep(.02)
                self.assertTrue(all(t['zoneInfo'] is None for t in request('/api/tags')['tags']))
                request('/api/zones?'+urlencode(config(0)),True)
                self.assertTrue(all(t['zoneInfo'] is None for t in request('/api/tags')['tags']))
                with self.assertRaises(HTTPError):request('/api/zones?'+urlencode(config(7)),True)
                self.assertEqual(request('/api/zones')['ant']['1']['zone'],0)
            finally:process.terminate();process.wait(timeout=5)
            process=start()
            try:
                saved=request('/api/zones');self.assertTrue(saved['configured']);self.assertEqual(saved['ant']['1']['zone'],0)
            finally:process.terminate();process.wait(timeout=5)
