"""Native companion UI: runtime language selection never rewrites chat history."""
import tkinter as tk
from tkinter import ttk

from .i18n import Language, game_language
from .settings import Settings, user_dir


class Panel:
    def __init__(self, root, settings=None):
        self.root = root
        self.settings = settings or Settings()
        self.lang = Language(self.settings.values['ui_language'], game_language(user_dir()))
        self.widgets = []
        self.root.title('Diplomatic Channel')
        self.root.geometry('840x620')
        bar = ttk.Frame(root, padding=10)
        bar.pack(fill='x')
        self.label(bar, 'language').pack(side='left')
        self.language = ttk.Combobox(bar, state='readonly', width=16)
        self.language.pack(side='left', padx=10)
        self.language.bind('<<ComboboxSelected>>', self.change_language)
        self.label(root, 'prototype').pack(anchor='w', padx=10)
        self.label(root, 'waiting').pack(anchor='w', padx=10, pady=10)
        self.status = tk.StringVar()
        ttk.Label(root, textvariable=self.status, wraplength=800).pack(side='bottom', fill='x', padx=10, pady=8)
        self.translate()

    def label(self, parent, key):
        widget = ttk.Label(parent)
        self.widgets.append((widget, key))
        return widget

    def button(self, parent, key, command):
        widget = ttk.Button(parent, command=command)
        self.widgets.append((widget, key))
        return widget

    def translate(self):
        for widget, key in self.widgets:
            widget.configure(text=self.lang.text(key))
        self.language.configure(values=[self.lang.text(k) for k in ('auto', 'russian', 'english')])
        self.language.current(('auto', 'ru', 'en').index(self.lang.selected))

    def change_language(self, event=None):
        self.lang.selected = ('auto', 'ru', 'en')[self.language.current()]
        self.settings.values['ui_language'] = self.lang.selected
        self.settings.save()
        self.translate()


def main():
    root = tk.Tk()
    Panel(root)
    root.mainloop()


if __name__ == '__main__':
    main()
