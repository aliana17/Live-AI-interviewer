"""Speech endpoint contract checks without external voice services or model downloads."""
from unittest.mock import AsyncMock, patch
from support import BaseCase, main

class SpeechTests(BaseCase):
    def setUp(self):
        super().setUp()
        with main.DB() as db:
            session=main.Interview(owner_id='speaker',role='Engineer',status='interviewing')
            db.add(session);db.flush()
            q=main.Question(interview_id=session.id,position=0,text='Describe a project.')
            db.add(q);db.flush();session.current_question_id=q.id;db.commit();self.qid=q.id

    def test_owner_only(self):
        self.assertEqual(self.client.post(f'/questions/{self.qid}/speech').status_code, 401)
        other = {'Authorization': 'Bearer ' + main.issue_token('other')}
        self.assertEqual(self.client.post(f'/questions/{self.qid}/speech', headers=other).status_code, 404)

    def test_mp3_and_service_failure(self):
        with patch.object(main, 'synthesize_question', AsyncMock(return_value=b'mp3')):
            r = self.client.post(f'/questions/{self.qid}/speech', headers=self.headers)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers['content-type'], 'audio/mpeg')
        with patch.object(main, 'synthesize_question', AsyncMock(side_effect=RuntimeError())):
            self.assertEqual(self.client.post(f'/questions/{self.qid}/speech', headers=self.headers).status_code, 503)

    def test_transcript_is_reviewable_not_auto_submitted(self):
        with patch.object(main, 'transcribe_audio', return_value={'text': 'My spoken answer', 'segments': [], 'language': 'en'}):
            r = self.client.post(f'/questions/{self.qid}/transcribe', headers=self.headers, files={'file': ('answer.webm', b'audio', 'audio/webm')})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()['text'], 'My spoken answer')
        with main.DB() as db:
            self.assertEqual(len(db.get(main.Question, self.qid).answers), 0)

    def test_silence_and_empty_recording(self):
        with patch.object(main, 'transcribe_audio', side_effect=ValueError('No speech detected')):
            r = self.client.post(f'/questions/{self.qid}/transcribe', headers=self.headers, files={'file': ('answer', b'audio')})
            self.assertEqual(r.status_code, 422)
        r = self.client.post(f'/questions/{self.qid}/transcribe', headers=self.headers, files={'file': ('answer', b'')})
        self.assertEqual(r.status_code, 422)


