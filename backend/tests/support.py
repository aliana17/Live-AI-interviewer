import atexit
import os
import tempfile
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

directory = tempfile.TemporaryDirectory()
os.environ['DATABASE_URL'] = 'sqlite:///' + str(Path(directory.name) / 'test.db')
from fastapi.testclient import TestClient
from app import main

def cleanup():
    main.engine.dispose()
    directory.cleanup()
atexit.register(cleanup)

class BaseCase(unittest.TestCase):
    def setUp(self):
        main.Base.metadata.drop_all(main.engine)
        main.Base.metadata.create_all(main.engine)
        self.client = TestClient(main.app, base_url='https://testserver')
        with main.DB() as db:
            db.add(main.User(id='speaker',email='speaker@example.com',password_hash='unused'))
            db.add(main.User(id='other',email='other@example.com',password_hash='unused'))
            db.commit()
        self.headers = {'Authorization': 'Bearer ' + main.issue_token('speaker')}
