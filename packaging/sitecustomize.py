"""Runs first in the Python inside the AppImage and the .tar.gz: points it, GTK
and OpenSSL at the files that came with them. Settings, fonts, certificates and
graphics drivers are still the computer's own.
"""
import os
import sys

runtime = sys.prefix
app = os.path.dirname(runtime)
share = os.path.join(os.path.dirname(os.path.dirname(app)), "share")

sys.path[:0] = [os.path.join(app, "vendor"), app]
os.environ.update(
    GI_TYPELIB_PATH=f"{runtime}/lib/girepository-1.0",
    GIO_MODULE_DIR=f"{runtime}/lib/gio/modules",
    GDK_PIXBUF_MODULE_FILE=f"{runtime}/lib/loaders.cache",
    GTK_EXE_PREFIX=runtime,  # or GTK would load the computer's own GTK add-ons
    XDG_DATA_DIRS=f"{share}:{os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share'}",
)
if "SSL_CERT_FILE" not in os.environ:
    for certificates in ("/etc/ssl/certs/ca-certificates.crt",  # Debian, Ubuntu, Arch
                         "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",  # Fedora
                         "/etc/ssl/ca-bundle.pem"):  # openSUSE
        if os.path.exists(certificates):
            os.environ["SSL_CERT_FILE"] = certificates
            break
