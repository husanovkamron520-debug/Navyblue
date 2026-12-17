import ast
import unittest
from pathlib import Path


BOT_SOURCE = (Path(__file__).resolve().parents[1] / "bot.py").read_text(encoding="utf-8")


class ArchivedFeatureTests(unittest.TestCase):
    def test_word_crossword_generator_is_exposed_without_reenabling_puzzle_webapp(self):
        self.assertIn("[BTN_CROSS]", BOT_SOURCE)
        self.assertIn('CommandHandler("krossvord", crossword_command, filters=filters.ChatType.PRIVATE)', BOT_SOURCE)
        self.assertIn('CallbackQueryHandler(cw_callback, pattern=r"^cw:")', BOT_SOURCE)
        self.assertIn('for _flag in ("_ppt_wait", "_cw_wait")', BOT_SOURCE)
        self.assertIn("def _cw_make_docx(", BOT_SOURCE)
        self.assertIn("from docx import Document", BOT_SOURCE)
        self.assertNotIn("MessageHandler(filters.StatusUpdate.WEB_APP_DATA, puzzle_webapp_data)", BOT_SOURCE)
        self.assertNotIn("cw_match = re.match(", BOT_SOURCE)

    def test_collapsed_menu_removes_legacy_keyboard_and_role_menus_expose_only_word_crossword(self):
        tree = ast.parse(BOT_SOURCE)
        functions = {
            node.name: ast.get_source_segment(BOT_SOURCE, node)
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        collapsed = functions["collapsed_menu"]
        teacher = functions["teacher_menu"]
        student = functions["student_menu"]
        self.assertIn("return ReplyKeyboardRemove()", collapsed)
        self.assertNotIn("BTN_EDU", collapsed)
        self.assertNotIn("BTN_SUPPLY", collapsed)
        for menu in (teacher, student):
            self.assertIn("BTN_CROSS", menu)
            self.assertNotIn("BTN_TASK", menu)

    def test_crossword_topic_is_routed_before_supply_chain_text_handler(self):
        priority = BOT_SOURCE.index('for _priority_flag in ("_cw_wait", "_ppt_wait"):')
        supply_handler = BOT_SOURCE.index("if await supply_chain.on_text_handler()(update, context):")
        self.assertLess(priority, supply_handler)
        self.assertIn("await _cw_ask_count(update.message, context, _topic)", BOT_SOURCE)
        self.assertIn("await _cw_generate_and_send(update.message, context, _topic, _count)", BOT_SOURCE)

    def test_museum_is_not_registered_as_an_active_bot_feature(self):
        self.assertNotIn("museum.install(app)", BOT_SOURCE)
        self.assertNotIn("museum.on_text(update, context, text, _is_btn)", BOT_SOURCE)
        self.assertNotIn("museum.on_media(update, context)", BOT_SOURCE)

    def test_archived_feature_storage_keys_are_preserved(self):
        self.assertIn('CW_APP_FILE = "cw_app_store.json"', BOT_SOURCE)
        self.assertIn('PUZZLE_FILE = "puzzle_results.json"', BOT_SOURCE)


if __name__ == "__main__":
    unittest.main()
