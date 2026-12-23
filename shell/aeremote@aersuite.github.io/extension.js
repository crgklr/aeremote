// A Quick Settings tile that opens the Apple TV remote, or brings it forward.
// It is lit while the remote is open.
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import Shell from 'gi://Shell';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {QuickToggle, SystemIndicator} from 'resource:///org/gnome/shell/ui/quickSettings.js';

const APP = 'io.github.aersuite.aeremote.desktop';

const RemoteTile = GObject.registerClass(
class RemoteTile extends QuickToggle {
    _init(icon) {
        super._init({title: 'TV Remote', gicon: icon});
        this._apps = Shell.AppSystem.get_default();
        this._apps.connectObject(
            'app-state-changed', () => this._sync(),
            'installed-changed', () => this._sync(), this);
        this.connect('clicked', () => this._open());
        this._sync();
    }

    _sync() {
        const app = this._apps.lookup_app(APP);
        this.visible = app !== null;
        this.checked = app !== null && app.state !== Shell.AppState.STOPPED;
    }

    _open() {
        this._apps.lookup_app(APP)?.activate();
        Main.panel.closeQuickSettings();
    }
});

export default class RemoteExtension extends Extension {
    enable() {
        const icon = Gio.icon_new_for_string(`${this.path}/tv-remote-symbolic.svg`);
        this._indicator = new SystemIndicator();
        this._indicator.quickSettingsItems.push(new RemoteTile(icon));
        Main.panel.statusArea.quickSettings.addExternalIndicator(this._indicator);
    }

    disable() {
        this._indicator.quickSettingsItems.forEach(item => item.destroy());
        this._indicator.destroy();
        this._indicator = null;
    }
}
