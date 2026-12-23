import unittest
from base64 import b64decode
from unittest.mock import patch

from proteus import Model
from trytond import config
from trytond.tests.test_tryton import drop_db
from trytond.tests.tools import activate_modules


class TestSendMessage(unittest.TestCase):

    def setUp(self):
        drop_db()
        super().setUp()

    def tearDown(self):
        drop_db()
        super().tearDown()

    def test(self):
        activate_modules('marketing_email_template')
        EmailList = Model.get('marketing.email.list')
        Email = Model.get('marketing.email')
        Message = Model.get('marketing.email.message')
        sender = config.get('email', 'from', default='')
        self.addCleanup(config.set, 'email', 'from', sender)
        config.set('email', 'from', 'sender@example.com')

        mailing_list = EmailList(name='Newsletter')
        mailing_list.save()
        recipient = Email(list_=mailing_list, email='reader@example.com')
        recipient.save()
        data = 'R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=='
        image = f'<img src="data:image/gif;base64,{data}" alt="Logo"/>'
        content = (
            f'<html><body>Hello {image}{image}'
            '<img src="https://example.com/banner.png"/></body></html>')
        message = Message(list_=mailing_list, title='News', content=content)
        message.save()
        wizard = message.click('send_test')
        wizard.form.email = recipient
        with patch('trytond.sendmail.get_smtp_server') as smtp:
            wizard.execute('send')
        send = smtp.return_value.send_message
        send.assert_called_once()
        msg = send.call_args.args[0]
        related = msg.get_body(('related',))
        html, logo = related.iter_parts()
        self.assertEqual(logo.get_content_type(), 'image/gif')
        self.assertEqual(logo.get_content_disposition(), 'inline')
        self.assertEqual(logo.get_content(), b64decode(data))
        cid = logo['Content-ID'][1:-1]
        self.assertEqual(html.get_content().count(f'cid:{cid}'), 2)
        self.assertIn('https://example.com/banner.png', html.get_content())
        self.assertNotIn('data:image', html.get_content())
        plain = msg.get_body(('plain',))
        if plain is not None:
            self.assertIn('Logo', plain.get_content())
            self.assertNotIn(data, plain.get_content())
        message.reload()
        self.assertEqual(message.content, content)
        self.assertEqual(message.state, 'draft')

        Cron = Model.get('ir.cron')
        cron, = Cron.find([('method', '=', 'marketing.email.message|process')])
        with patch('trytond.sendmail.get_smtp_server') as smtp:
            send = smtp.return_value.send_message
            send.return_value = {}
            message.click('send')
            cron.click('run_once')
            message.reload()
            self.assertEqual(message.state, 'sent')
            send.assert_called_once()

            message.click('draft')
            self.assertEqual(message.state, 'draft')
            self.assertEqual(message.content, content)
            message.title = 'Corrected news'
            message.save()
            send.assert_called_once()
            message.click('send')
            cron.click('run_once')
            self.assertEqual(send.call_count, 2)
            resent = send.call_args.args[0]
            self.assertEqual(resent['Subject'], 'Corrected news')
            self.assertIsNotNone(resent.get_body(('related',)))
        message.reload()
        self.assertEqual(message.state, 'sent')
