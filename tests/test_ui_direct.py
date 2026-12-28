"""Offscreen Qt interaction tests; no BlueZ access."""
import os
import time
import unittest
try:
    from PySide6.QtWidgets import QApplication,QAbstractSlider,QPushButton
    from edifier_m90.ui import Window
except ImportError:
    QApplication=None
from edifier_m90.demo import Demo

@unittest.skipIf(QApplication is None,"Qt absent")
class TestDirectUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.w=Window(True);self.demo=Demo();self.calls=[]
        async def record(key,value):
            self.calls.append((key,value))
            return await self.demo.execute(key,value)
        self.w.backend=record
        self.w.show()
        self.wait(.15);self.wait_idle()
    def tearDown(self):
        self.wait_idle()
        self.w.close();self.app.processEvents()
    def wait(self,seconds):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            self.app.processEvents();time.sleep(.01)
    def wait_idle(self):
        end=time.monotonic()+3
        while self.w.worker is not None and time.monotonic()<end:
            self.app.processEvents();time.sleep(.01)
        self.assertIsNone(self.w.worker)
    def test_startup_is_single_read(self):
        self.wait(.4)
        self.assertEqual(self.calls,[(None,None)])
        self.assertTrue(self.w.volume.isEnabled())
        self.w.hide();self.w.show();self.wait(.4)
        self.assertEqual(self.calls,[(None,None)])
    def test_reload_never_writes(self):
        self.wait(.45)
        self.assertEqual(self.calls,[(None,None)])
        self.assertFalse(any(b.text() in ("Appliquer","OK") for b in self.w.findChildren(QPushButton)))
    def test_direct_combobox(self):
        c=self.w.controls["sub"]
        c.setCurrentIndex(c.findData(2))
        self.wait(.4);self.assertEqual(self.calls,[(None,None)])
        c.activated.emit(c.currentIndex());self.wait_idle()
        self.assertEqual(self.calls,[(None,None),("sub",2)])
        self.assertEqual(self.w.state["sub"],2)
        self.assertEqual(self.w.state["volume"],12)
        self.assertTrue(self.w.volume.isEnabled())
        self.assertIn("lectures précédentes",self.w.status.text())
    def test_direct_switch(self):
        c=self.w.controls["multipoint"]
        c.click();self.wait_idle()
        self.assertEqual(self.calls,[(None,None),("multipoint",True)])
    def test_drag_coalesces_to_one_write(self):
        s=self.w.volume
        s.setSliderDown(True)
        s.setValue(20);s.setValue(25);s.setValue(27)
        self.wait(.4);self.assertEqual(self.calls,[(None,None)])
        s.setSliderDown(False)
        self.wait(.5);self.wait_idle()
        self.assertEqual(self.calls,[(None,None),("volume",27)])
    def test_keyboard_steps_coalesce(self):
        s=self.w.volume
        s.triggerAction(QAbstractSlider.SliderAction.SliderSingleStepAdd)
        s.triggerAction(QAbstractSlider.SliderAction.SliderSingleStepAdd)
        self.wait(.5);self.wait_idle()
        self.assertEqual(self.calls,[(None,None),("volume",14)])
    def test_eq_change_only_after_custom_and_release(self):
        slider=self.w.eq_controls[0]
        self.assertFalse(slider.isEnabled())
        c=self.w.controls["profile"]
        c.setCurrentIndex(c.findData(3));c.activated.emit(c.currentIndex())
        self.wait_idle();self.assertTrue(slider.isEnabled())
        slider.setSliderDown(True);slider.setValue(3);self.wait(.4)
        self.assertEqual(len(self.calls),2)
        slider.setSliderDown(False);self.wait(.5);self.wait_idle()
        self.assertEqual(self.calls[2],("eq",[0,0,62,9]))
if __name__=="__main__":unittest.main()
