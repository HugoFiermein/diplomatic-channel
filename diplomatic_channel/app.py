"""The playable-path panel. API work is threaded; SQLite and Tk stay on the UI thread."""
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from .adapter import LogTail
from .bridge import WindowsBridge
from .core import Engine, Rejected
from .discovery import discover_install
from .install import install, uninstall
from .offline import OfflineProvider
from .provider import Provider, validate_url
from .runtime import Runtime
from .secrets import save_key
from .settings import Settings, user_dir
from .ui import Panel


class App(Panel):
    def __init__(self, root, settings=None):
        super().__init__(root, settings)
        self.root.geometry('1020x820')
        self.userdir = user_dir()
        self.game, version = discover_install()
        self.engine = Engine(self.settings.root / 'conversations.sqlite')
        self.bridge = WindowsBridge(self.userdir)
        self.runtime = Runtime(self.engine, self.settings, self.userdir, version, self.bridge)
        self.tail = LogTail(self.userdir / 'logs/game.log')
        self.provider = Provider(self.settings)
        self.results = queue.Queue()
        self.busy = False
        self.room = None
        self.room_ids = []
        self.deal_ids = []
        self.inbox_rows = []
        self.last_status = ('waiting', {})
        self.settings_window = None
        self.futures_alive = True
        controls = ttk.Frame(root, padding=8)
        controls.pack(fill='x')
        self.button(controls, 'settings', self.show_settings).pack(side='left')
        self.button(controls, 'install', self.install_mod).pack(side='left', padx=5)
        self.button(controls, 'refresh_game', self.refresh_game).pack(side='left')
        self.label(root, 'pause').pack(anchor='w', padx=10)
        body = ttk.Panedwindow(root, orient='horizontal')
        body.pack(fill='both', expand=True, padx=10, pady=8)
        left, right = ttk.Frame(body), ttk.Frame(body)
        body.add(left, weight=1)
        body.add(right, weight=4)
        self.label(left, 'country').pack(anchor='w')
        self.country = ttk.Combobox(left, state='readonly', width=26)
        self.country.pack(fill='x')
        self.button(left, 'open', self.open_chat).pack(fill='x', pady=4)
        self.button(left, 'invite', self.invite).pack(fill='x')
        self.label(left, 'rooms').pack(anchor='w', pady=(12, 0))
        self.rooms_list = tk.Listbox(left, height=9, exportselection=False)
        self.rooms_list.pack(fill='both', expand=True)
        self.rooms_list.bind('<<ListboxSelect>>', self.select_room)
        self.label(left, 'inbox').pack(anchor='w')
        self.inbox_list = tk.Listbox(left, height=5, exportselection=False)
        self.inbox_list.pack(fill='x')
        self.button(left, 'reply', self.reply_letter).pack(fill='x')
        self.history_box = tk.Text(right, state='disabled', wrap='word', height=14, font=('Segoe UI', 10))
        self.history_box.pack(fill='both', expand=True)
        senderbar = ttk.Frame(right)
        senderbar.pack(fill='x', pady=4)
        self.label(senderbar, 'address').pack(side='left')
        self.addressee = ttk.Combobox(senderbar, state='readonly', width=14)
        self.addressee.pack(side='left', padx=6)
        self.send_button = self.button(senderbar, 'send', self.send)
        self.send_button.pack(side='right')
        self.input = tk.Text(right, height=3, wrap='word', font=('Segoe UI', 10))
        self.input.pack(fill='x')
        self.input.bind('<Control-Return>', lambda e: self.send())
        self.label(right, 'deals').pack(anchor='w', pady=(8, 0))
        self.deal_list = tk.Listbox(right, height=5, exportselection=False)
        self.deal_list.pack(fill='x')
        self.deal_list.bind('<<ListboxSelect>>', self.show_deal_details)
        self.deal_details = tk.Text(right, height=3, wrap='word', state='disabled', font=('Segoe UI', 9))
        self.deal_details.pack(fill='x')
        actions = ttk.Frame(right)
        actions.pack(fill='x', pady=4)
        self.button(actions, 'accept', self.accept).pack(side='left')
        self.button(actions, 'execute', self.execute).pack(side='right')
        self.translate()
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.root.after(300, self.tick)

    def format_error(self, error):
        if isinstance(error, Rejected):
            values = {k: self.format_error(v) if isinstance(v, Rejected) else self.lang.text(v) if isinstance(v, str) and v in ('bad_mods',) else v for k, v in error.values.items()}
            return self.lang.text(error.key, **values)
        return self.lang.text('api_error')

    def notice(self, key, **values):
        self.last_status = (key, values)
        rendered = {k: self.format_error(v) if isinstance(v, Rejected) else v for k, v in values.items()}
        self.status.set(self.lang.text(key, **rendered))

    def guard(self, func):
        try:
            return func()
        except Rejected as error:
            self.notice(error.key, **error.values)
        except (OSError, ValueError, KeyError):
            self.notice('api_error')

    def translate(self):
        super().translate()
        if hasattr(self, 'last_status'):
            self.notice(self.last_status[0], **self.last_status[1])
            self.refresh_views()
        if getattr(self, 'settings_window', None):
            self.settings_window.title(self.lang.text('settings'))
            for widget, key, values in self.settings_labels:
                widget.configure(text=self.lang.text(key, **values))

    def selected_country(self):
        text = self.country.get()
        country = text.split(' — ', 1)[0]
        if country not in self.runtime.nations or country == self.engine.player:
            raise Rejected('no_country')
        return country

    def open_chat(self):
        def run():
            self.room = self.engine.private(self.selected_country())
            self.refresh_views()
        self.guard(run)

    def invite(self):
        def run():
            if not self.room:
                raise Rejected('no_room')
            self.room = self.engine.invite(self.room, self.selected_country())
            self.notice('share_hint')
            self.refresh_views()
        self.guard(run)

    def select_room(self, event=None):
        selected = self.rooms_list.curselection()
        if selected:
            self.room = self.room_ids[selected[0]]
            self.refresh_views()

    def refresh_views(self):
        countries = [f"{k} — {v.get('name', k)}" for k, v in self.runtime.nations.items() if k != self.engine.player]
        self.country.configure(values=countries)
        if countries and self.country.get() not in countries:
            self.country.current(0)
        rooms = self.engine.rooms()
        self.room_ids = [r['id'] for r in rooms]
        self.rooms_list.delete(0, 'end')
        for r in rooms:
            self.rooms_list.insert('end', ' / '.join(r['members']))
        previous_selection = self.deal_list.curselection()
        previous_deal = self.deal_ids[previous_selection[0]] if previous_selection and previous_selection[0] < len(self.deal_ids) else None
        self.deal_list.delete(0, 'end')
        self.deal_ids = []
        if self.room in self.room_ids:
            self.rooms_list.selection_set(self.room_ids.index(self.room))
            members = self.engine._room(self.room)['members']
            targets = [m for m in members if m != self.engine.player]
            self.addressee.configure(values=targets)
            if self.addressee.get() not in targets:
                self.addressee.set(targets[0] if targets else '')
            text = '\n\n'.join(m['speaker'] + ': ' + m['text'] for m in self.engine.history(self.room))
            self.history_box.configure(state='normal')
            self.history_box.delete('1.0', 'end')
            self.history_box.insert('end', text)
            self.history_box.configure(state='disabled')
            self.history_box.see('end')
            for d in self.engine.deals(self.room):
                self.deal_ids.append(d['id'])
                text = self.lang.text('delivery', **{k: d[k] for k in ('donor', 'recipient', 'equipment', 'quantity')})
                text += ' | ' + self.lang.text(d['status']) + ' | ' + self.lang.text('accepted', countries=', '.join(d['accepted']))
                if d.get('result') and d['result'].get('status') in ('stock', 'stale'):
                    text += ' | ' + self.lang.text(d['result']['status'])
                if d.get('result') and all(k in d['result'] for k in ('db', 'da', 'rb', 'ra')):
                    text += ' | ' + self.lang.text('evidence', **{k: d['result'][k] for k in ('db', 'da', 'rb', 'ra')})
                self.deal_list.insert('end', text)
        if previous_deal in self.deal_ids:
            self.deal_list.selection_set(self.deal_ids.index(previous_deal))
        self.show_deal_details()
        self.inbox_rows = self.engine.inbox()
        self.inbox_list.delete(0, 'end')
        for letter in self.inbox_rows:
            self.inbox_list.insert('end', ('● ' if letter['unread'] else '') + letter['sender'] + ': ' + letter['text'][:45])

    def show_deal_details(self, event=None):
        selected = self.deal_list.curselection()
        self.deal_details.configure(state='normal')
        self.deal_details.delete('1.0', 'end')
        if selected:
            self.deal_details.insert('end', self.deal_list.get(selected[0]))
        self.deal_details.configure(state='disabled')

    def selected_deal(self):
        selected = self.deal_list.curselection()
        if not selected:
            raise Rejected('no_selection')
        return self.deal_ids[selected[0]]

    def accept(self):
        def run():
            self.engine.assent(self.selected_deal(), self.engine.player)
            self.refresh_views()
        self.guard(run)

    def execute(self):
        def run():
            deal_id = self.selected_deal()
            deal = self.engine.deal(deal_id)
            delivery = self.lang.text('delivery', **{k: deal[k] for k in ('donor', 'recipient', 'equipment', 'quantity')})
            if messagebox.askyesno(self.lang.text('confirm_title'), self.lang.text('confirm_body', delivery=delivery), parent=self.root):
                self.runtime.execute(deal_id)
                self.notice('bridge_sent')
                self.refresh_views()
        self.guard(run)

    def start_request(self, room, speaker, request, initiative=False):
        if self.busy:
            return
        self.busy = True
        self.send_button.state(['disabled'])
        self.notice('api_busy')
        session = self.engine.session
        selected_provider = OfflineProvider() if self.settings.values['offline_test'] else self.provider
        def worker():
            try:
                reply, error = selected_provider.chat(request), None
            except Exception as caught:
                reply, error = None, caught if isinstance(caught, Rejected) else Rejected('api_error')
            self.results.put((room, speaker, session, initiative, reply, error))
        threading.Thread(target=worker, daemon=True).start()

    def send(self):
        def run():
            if self.busy:
                return
            if not self.room or not self.runtime.ready:
                raise Rejected('no_snapshot')
            speaker = self.addressee.get()
            text = self.input.get('1.0', 'end').strip()
            members = self.engine._room(self.room)['members']
            request = self.engine.prepare_turn(self.room, speaker, text, self.runtime.facts(members))
            self.input.delete('1.0', 'end')
            self.refresh_views()
            self.start_request(self.room, speaker, request)
        self.guard(run)

    def reply_letter(self):
        selected = self.inbox_list.curselection()
        if selected:
            letter = self.inbox_rows[selected[0]]
            self.room = letter['room']
            self.engine.read_letter(letter['id'])
            self.refresh_views()

    def refresh_game(self):
        def run():
            if not self.runtime.ready:
                raise Rejected('bridge_unverified')
            player = self.engine.player
            self.bridge.execute(f'eval_effect {player} = {{ dc_export = yes }}\n')
        self.guard(run)

    def install_mod(self):
        def run():
            install(self.userdir, self.settings.root)
            self.notice('installed')
        self.guard(run)

    def uninstall_mod(self):
        def run():
            uninstall(self.userdir, self.settings.root)
            self.notice('uninstalled')
        self.guard(run)

    def show_settings(self):
        if self.settings_window:
            self.settings_window.lift()
            return
        window = tk.Toplevel(self.root)
        self.settings_window = window
        window.title(self.lang.text('settings'))
        window.protocol('WM_DELETE_WINDOW', lambda: (window.destroy(), setattr(self, 'settings_window', None)))
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill='both', expand=True)
        fields = {}
        self.settings_labels = []
        def translated(widget, key, **values):
            widget.configure(text=self.lang.text(key, **values))
            self.settings_labels.append((widget, key, values))
            return widget
        labels = {'base_url': 'endpoint', 'model': 'model', 'requests_per_minute': 'rpm',
                  'requests_per_day': 'rpd', 'max_output_tokens': 'max_tokens', 'timeout_seconds': 'timeout', 'profile': 'profile'}
        for row, (field, label) in enumerate(labels.items()):
            translated(ttk.Label(frame), label).grid(row=row, column=0, sticky='w', pady=3)
            var = tk.StringVar(value=str(self.settings.values[field]))
            fields[field] = var
            ttk.Entry(frame, textvariable=var, width=52).grid(row=row, column=1, sticky='ew')
        translated(ttk.Label(frame), 'key').grid(row=7, column=0, sticky='w')
        key = ttk.Entry(frame, show='•', width=52)
        key.grid(row=7, column=1)
        translated(ttk.Label(frame), 'key_keep').grid(row=8, columnspan=2, sticky='w', pady=4)
        toggles = {}
        for row, field in ((9, 'initiative'), (10, 'track_usage'), (13, 'offline_test')):
            var = tk.BooleanVar(value=self.settings.values[field])
            toggles[field] = var
            label_key = {'initiative': 'initiative', 'track_usage': 'usage', 'offline_test': 'fixture'}[field]
            translated(ttk.Checkbutton(frame, variable=var), label_key).grid(row=row, columnspan=2, sticky='w')
        translated(ttk.Label(frame), 'version', version=self.runtime.version).grid(row=11, columnspan=2, sticky='w')
        def save():
            def run():
                values = dict(self.settings.values)
                for field, var in fields.items():
                    if field in ('base_url', 'model', 'profile'):
                        values[field] = var.get().strip()
                    else:
                        try:
                            number = int(var.get())
                            limits = {'requests_per_minute': 60, 'requests_per_day': 10000, 'max_output_tokens': 8000, 'timeout_seconds': 180}
                            if not 1 <= number <= limits[field]:
                                raise ValueError()
                        except ValueError:
                            raise Rejected('bad_settings') from None
                        values[field] = number
                validate_url(values['base_url'])
                values.update({field: var.get() for field, var in toggles.items()})
                if key.get().strip():
                    save_key(self.settings, key.get().strip())
                    key.delete(0, 'end')
                self.settings.values = values
                self.settings.save()
                self.runtime.engine.initiative = values['initiative']
                self.notice('saved')
                window.destroy()
                self.settings_window = None
            self.guard(run)
        translated(ttk.Button(frame, command=save), 'save').grid(row=12, column=1, sticky='e', pady=8)
        translated(ttk.Button(frame, command=self.uninstall_mod), 'uninstall').grid(row=12, column=0)

    def tick(self):
        if not self.futures_alive:
            return
        try:
            reset, lines = self.tail.read()
            if reset:
                self.runtime.invalidate()
            changed = self.engine.expire_receipts()
            for line in lines:
                result = self.runtime.feed(line)
                if result == 'open':
                    self.root.deiconify()
                    self.root.lift()
                    self.notice('profile_ready' if self.runtime.profile.writable else 'profile_readonly',
                                **({} if self.runtime.profile.writable else {'reason': self.runtime.profile.reason}))
                elif result == 'loaded':
                    self.room = None
                    self.notice('loaded')
                changed = changed or bool(result)
            while not self.results.empty():
                room, speaker, session, initiative, reply, error = self.results.get_nowait()
                self.busy = False
                self.send_button.state(['!disabled'])
                if error:
                    self.notice(error.key, **error.values)
                elif session != self.engine.session:
                    self.notice('changed_session')
                elif initiative:
                    if isinstance(reply, dict) and isinstance(reply.get('message'), str):
                        self.guard(lambda: self.engine.add_letter(speaker, reply['message']))
                else:
                    applied = self.guard(lambda: self.engine.apply_reply(room, speaker, reply, session))
                    if applied is not None and not self.settings.values['offline_test'] and self.provider.usage.get('total_tokens') is not None:
                        self.notice('api_usage', tokens=self.provider.usage['total_tokens'])
                changed = True
            if self.runtime.letters and not self.busy:
                letter = self.runtime.letters.pop(0)
                if letter['session'] == self.runtime.session and self.settings.values['initiative']:
                    room = self.engine.private(letter['sender'])
                    request = self.engine.context(room, letter['sender'])
                    request['facts'] = self.runtime.facts(self.engine._room(room)['members'])
                    request['observed_event'] = letter['kind']
                    request['instruction'] = 'Write one short initiative about the observed event. proposal=null, accept=[].'
                    self.start_request(room, letter['sender'], request, True)
            if changed:
                self.refresh_views()
        except (OSError, ValueError, KeyError):
            self.notice('api_error')
        self.root.after(350, self.tick)

    def close(self):
        self.futures_alive = False
        self.engine.close()
        self.root.destroy()


def main():
    import msvcrt
    settings = Settings()
    lock = (settings.root / 'panel.lock').open('a+b')
    if lock.tell() == 0:
        lock.write(b'0')
        lock.flush()
    lock.seek(0)
    root = tk.Tk()
    try:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            from .i18n import Language, game_language
            language = Language(settings.values['ui_language'], game_language(user_dir()))
            root.withdraw()
            messagebox.showinfo('Diplomatic Channel', language.text('already_running'), parent=root)
            root.destroy()
            return
        App(root, settings)
        root.mainloop()
    finally:
        lock.close()


if __name__ == '__main__':
    main()
