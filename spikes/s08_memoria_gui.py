"""Spike 08 — Memória em repouso: janela PySide6 (Widgets + QSS glossy) vs Tkinter.

Mede o working set do processo ~1,5 s após exibir a janela.
"""
import sys, psutil
qual = sys.argv[1]
proc = psutil.Process()
if qual == "pyside6":
    from PySide6.QtWidgets import QApplication, QWidget, QPushButton, QVBoxLayout, QLabel
    from PySide6.QtCore import QTimer
    app = QApplication([])
    w = QWidget(); w.resize(900, 600); w.setWindowTitle("AeroRAW — teste")
    w.setStyleSheet("""
      QWidget { font-family: 'Segoe UI'; font-size: 10pt;
        background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #e8fbff, stop:1 #9fe3ef); }
      QPushButton { border:1px solid #1d7f8c; border-radius:6px; padding:8px 18px; color:#063c44;
        background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #ffffff, stop:0.49 #c9f3a0, stop:0.5 #8fdc3c, stop:1 #b8ef6e); }
    """)
    lay = QVBoxLayout(w); lay.addWidget(QLabel("Arraste arquivos CR2 aqui")); lay.addWidget(QPushButton("Converter"))
    w.show()
    def medir():
        print(f"PySide6: working set={proc.memory_info().rss/2**20:.0f} MB  privado={proc.memory_info().private/2**20:.0f} MB"); app.quit()
    QTimer.singleShot(1500, medir); app.exec()
else:
    import tkinter as tk
    root = tk.Tk(); root.geometry("900x600"); tk.Label(root, text="Arraste arquivos CR2 aqui").pack(); tk.Button(root, text="Converter").pack()
    def medir():
        print(f"Tkinter: working set={proc.memory_info().rss/2**20:.0f} MB  privado={proc.memory_info().private/2**20:.0f} MB"); root.destroy()
    root.after(1500, medir); root.mainloop()
