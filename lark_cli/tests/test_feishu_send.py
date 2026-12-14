import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lark_cli import lark_send_msg as sender
from lark_cli.lark_card_utils import read_card, validate_card


CARD = {"schema":"2.0", "body":{"elements":[{"tag":"markdown", "content":"引号 \" 和中文、100%"}]}}


class CardTests(unittest.TestCase):
    def test_read_utf8_bom(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "card.json"
            path.write_text(json.dumps(CARD,ensure_ascii=False),encoding="utf-8-sig")
            self.assertEqual(read_card(path),CARD)

    def test_legacy_card(self):
        self.assertEqual(validate_card({"elements":[{"tag":"div"}]})["elements"][0]["tag"],"div")

    def test_reject_message_wrapper_or_invalid_structure(self):
        for card in ([],{}, {"schema":"3.0"}, {"msg_type":"interactive","content":"{}"},
                     {"schema":"2.0","elements":[{"tag":"markdown"}]},
                     {"schema":"2.0","body":{"elements":["not-an-object"]}}):
            with self.subTest(card=card),self.assertRaises(ValueError):
                validate_card(card)

    def test_reject_nonstandard_json(self):
        with self.assertRaises(ValueError):
            validate_card({"elements":[{"tag":"markdown","value":float('nan')}]})

    def test_example(self):
        self.assertEqual(read_card(Path(sender.__file__).parent/"card.example.json")["header"]["template"],"green")


class SendTests(unittest.TestCase):
    def setUp(self):
        self.runner = patch.object(sender,"run",return_value=(0,'{"code":0,"data":{"message_id":"om_mock"}}',''))
        self.run = self.runner.start()
        self.logs = patch.object(sender,"log")
        self.logs.start()

    def tearDown(self):
        self.runner.stop()
        self.logs.stop()

    def args(self):
        return self.run.call_args.args[1]

    def test_default_user_text(self):
        self.assertEqual(sender.send("cli","oc_example","中文 \" 100% &"),0)
        args=self.args()
        self.assertEqual(args[args.index("--as")+1],"user")
        self.assertEqual(args[args.index("--text")+1],'中文 " 100% &')

    def test_bot_card(self):
        self.assertEqual(sender.send_card("cli","oc_example",CARD,identity="bot"),0)
        args=self.args()
        self.assertEqual(args[args.index("--as")+1],"bot")
        self.assertEqual(args[args.index("--msg-type")+1],"interactive")
        self.assertEqual(json.loads(args[args.index("--content")+1]),CARD)

    def test_dry_run_never_executes_cli(self):
        with patch("builtins.print"):
            self.assertEqual(sender.send_card("","oc_example",CARD,dry_run=True),0)
        self.run.assert_not_called()

    def test_dry_run_main_no_cli_lookup(self):
        with patch.object(sender,"find_cli") as find,patch("builtins.print"),patch("sys.argv",["send","--chat","oc_example","--text","hi","--dry-run"]):
            self.assertEqual(sender.main(),0)
        find.assert_not_called()
        self.run.assert_not_called()

    def test_idempotency_stable_and_distinct(self):
        sender.send_card("cli","oc_example",CARD)
        first=self.args()[-1]
        sender.send_card("cli","oc_example",dict(reversed(list(CARD.items()))))
        self.assertEqual(first,self.args()[-1])
        sender.send_card("cli","oc_example",CARD,identity="bot")
        self.assertNotEqual(first,self.args()[-1])
        self.assertLessEqual(len(first),50)

    def test_no_idem(self):
        sender.send_card("cli","oc_example",CARD,idem=False)
        self.assertNotIn("--idempotency-key",self.args())

    def test_missing_message_id(self):
        self.run.return_value=(0,'{}','')
        self.assertEqual(sender.send_card("cli","oc_example",CARD),3)

    def test_invalid_output(self):
        self.run.return_value=(0,'not json','')
        self.assertEqual(sender.send_card("cli","oc_example",CARD),3)

    def test_api_error(self):
        self.run.return_value=(0,'{"ok":false,"code":230002}','')
        self.assertEqual(sender.send_card("cli","oc_example",CARD),1)

    def test_authorization_error(self):
        self.run.return_value=(1,'{"error":{"type":"need_user_authorization"}}','')
        self.assertEqual(sender.send_card("cli","oc_example",CARD),2)

    def test_transport_error_uncertain(self):
        import subprocess
        self.run.side_effect=subprocess.TimeoutExpired('secret',120)
        self.assertEqual(sender.send_card("cli","oc_example",CARD),3)
        self.assertNotIn("secret",str(sender.log.call_args_list))

    def test_invalid_card_no_cli(self):
        with self.assertRaises(ValueError):sender.send_card("cli","oc_example",{})
        self.run.assert_not_called()

    def test_group_pagination(self):
        self.run.side_effect=[(0,json.dumps({"data":{"chats":[{"name":"群1","chat_id":"oc_1"}],"has_more":True,"page_token":"next"}}),''),
                              (0,json.dumps({"data":{"chats":[{"name":"群2","chat_id":"oc_2"}],"has_more":False}}),'')]
        self.assertEqual(len(sender.list_chats("cli")),2)
        self.assertIn("--page-token",self.args())
        self.assertNotIn("--page-all",self.args())

    def test_empty_list_reported(self):
        self.run.return_value=(0,'{"data":{"chats":[]}}','')
        with patch.object(sender,"find_cli",return_value="cli"),patch("sys.argv",["send","--list"]):
            self.assertEqual(sender.main(),0)
        self.assertIn("群列表为空",str(sender.log.call_args_list))

    def test_chat_id_skips_lookup(self):
        self.assertEqual(sender.resolve_chat("cli","oc_existing"),("oc_existing","oc_existing"))
        self.run.assert_not_called()

    def test_subprocess_uses_no_shell(self):
        self.runner.stop()
        from types import SimpleNamespace
        with patch.object(sender.subprocess,"run",return_value=SimpleNamespace(returncode=0,stdout="{}",stderr="")) as process:
            sender.run("native.exe",["--content",'100% & "中文"'])
        self.assertIs(process.call_args.kwargs["shell"],False)
        self.assertEqual(process.call_args.args[0],['native.exe','--content','100% & "中文"'])

    def test_cli_only_uses_path(self):
        with patch.object(sender.shutil,"which",return_value="installed.exe") as which,patch.object(sender,"resolve_cli_binary",return_value="native.exe") as resolve:
            self.assertEqual(sender.find_cli(),"native.exe")
        which.assert_called_once_with("lark-cli")
        resolve.assert_called_once_with("installed.exe")

    def test_cli_missing_has_install_hint(self):
        with patch.object(sender.shutil,"which",return_value=None),self.assertRaisesRegex(ValueError,"PATH 中找不到"):
            sender.find_cli()

    def test_wrapper_resolves_native_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            wrapper=Path(directory)/"lark-cli.cmd"
            native=Path(directory)/"node_modules/@larksuite/cli/bin/lark-cli.exe"
            native.parent.mkdir(parents=True)
            native.touch()
            with patch.object(sender.os,"name","nt"):
                self.assertEqual(sender.resolve_cli_binary(str(wrapper)),str(native))


if __name__ == "__main__": unittest.main()
