#!/usr/bin/env python3
"""Make scripts/device/settingsctl.dex, a Settings writer for the Android 5.x Echos (tools/dexasm).

    python3 tools/mksettingsctl.py [--out FILE] [--framework=ROOTFS]

Why this exists at all.  The light band sets the screen timeout with `settings put system screen_off_timeout <ms>`
(ring_band.c), and on rook - Android 5.1.1 - that write is refused.  As uid 1000, the user hassmic runs as
(device.conf DAEMON_USER), the command's stderr says:

    Error while accessing settings provider
    java.lang.SecurityException: null from uid 1000 not allowed to perform WRITE_SETTINGS
        at android.content.ContentProviderProxy.call(ContentProviderNative.java:645)
        at com.android.commands.settings.SettingsCmd.putForUser(SettingsCmd.java:254)

- and the Setting is left as it was, with the command exiting 0 all the same (rook, 2026-12-27).  root and adb's shell get
past the same command because they own every uid, and `content insert` on the same uri fails the same way.

5.1's `settings` is a plain program: it takes the provider over ActivityManagerNative.getContentProviderExternal and
writes with IContentProvider.call(null, "PUT_system", key, extras) - no calling package, because a command-line tool has
none (rook's settings.odex has putForUser, callPutCommand and the "PUT_system" strings; 5.1's SettingsCmd passes null
there).  Its SettingsProvider notes an OP_WRITE_SETTINGS app-op for that call, and AppOpsService refuses a note whose
package name is null - hence the "null from uid 1000".  The framework's own path never has the problem: an app's
ContentResolver always names its package, and the provider takes one that belongs to the calling uid and holds
WRITE_SETTINGS.  So this is the platform's settings command with its null filled in, which is what lets a program running
as the system uid write Settings on 5.x - the same reason a Settings app can and `settings` cannot.  The plain command has
always worked on the newer Echos this project ships for (the Shows, on 7.1 and 9), so ring_band.c asks for this only up to
API 22; and nothing here grants a permission - the same AppOps check runs, on a call it can now place.

    python3 tools/mksettingsctl.py --framework firmware/rook/rootfs   # every reference against rook's own framework

The equivalent Java (dexasm writes it; no try/catch, so anything thrown ends the process and shows up where stderr
goes - on the Echo, in the log):

    public class Settingsctl {
        public static void main(String[] a) {          // <system|secure|global> <key> <value> [calling package]
            if (a.length < 3) bad("usage: settingsctl <system|secure|global> <key> <value> [package]");
            Object method = put(a[0]);                 // Settings.CALL_METHOD_PUT_{SYSTEM,SECURE,GLOBAL}
            if (method == null) bad("settingsctl: not system, secure or global");
            // the package the provider is told about.  It has to be one of the calling uid's and hold WRITE_SETTINGS;
            // "android" is a package every Android gives to the system uid we run as (device.conf DAEMON_USER).  A name
            // of another uid's app is worse than nothing - AppOps' checkPackage aborts the process over it, rc 137
            // (rook, 2026-12-27) - so an empty fourth argument names nothing and this default stands.
            Object pkg = a.length > 3 && a[3].length() > 0 ? a[3] : "android";
            putcall(prov(), pkg, method, a[1], bundle(a[2]));
        }

        static Object put(String ns) {                 // the provider's call method of a namespace, null for none
            if (ns.equals("system")) return field("android.provider.Settings", "CALL_METHOD_PUT_SYSTEM");
            if (ns.equals("secure")) return field("android.provider.Settings", "CALL_METHOD_PUT_SECURE");
            if (ns.equals("global")) return field("android.provider.Settings", "CALL_METHOD_PUT_GLOBAL");
            return null;
        }

        static Object prov() {                         // the handle the platform's own command takes
            Object am = sinv0("android.app.ActivityManagerNative", "getDefault");
            Object token = cls("android.os.Binder").newInstance();     // AMS books the external access under it
            Object holder = inv(am, "getContentProviderExternal",
                                names3("java.lang.String", "int", "android.os.IBinder"),
                                vals3("settings", zero(), token));     // user 0: our own
            if (holder == null) bad("settingsctl: no settings provider for this user");
            return fget(holder, "provider");           // IActivityManager$ContentProviderHolder.provider
        }

        static Object bundle(Object value) {           // what the provider reads: Settings.NameValueTable.VALUE
            Object b = cls("android.os.Bundle").newInstance();
            inv(b, "putString", names2(), vals2(field("android.provider.Settings$NameValueTable", "VALUE"), value));
            return b;
        }

        static void putcall(Object provider, Object pkg, Object method, Object key, Object args) {
            // IContentProvider.call(callingPackage, method, key, extras).  The one line that differs from the
            // platform's command is its first argument: null there, which 5.1 reads as an app noting an app-op for a
            // package that does not exist.
            inv(provider, "call", names4("java.lang.String", "java.lang.String", "java.lang.String",
                                         "android.os.Bundle"), vals4(pkg, method, key, args));
        }

        static Object sinv0(String c, String n) { return cls(c).getMethod(n, new Class[0]).invoke(null); }
        static Object field(String c, String n) { return cls(c).getField(n).get(null); }
        static Object fget(Object o, String n)  { return o.getClass().getField(n).get(o); }
        static Object cls(String n) {                  // Class.forName knows no primitive types
            if (n.equals("int")) return Integer.TYPE;
            return Class.forName(n);
        }
        static Object inv(Object o, String n, String[] ps, Object[] as) {    // an instance method, by name
            Class[] cs = new Class[ps.length];
            for (int i = 0; i < ps.length; i++) cs[i] = cls(ps[i]);
            return o.getClass().getMethod(n, cs).invoke(o, as);
        }
        static void bad(String m) { System.err.println(m); System.exit(2); }   // nothing returns from here
    }

dexasm has no try/catch: whatever the provider throws (the SecurityException above, an RemoteException of a dead
service) ends the process and reaches stderr, which is what we want - a refused write should be seen.  The band writes
the timeout only when it changes, so its next pass retries anyway.

Like the other Echo dexes this one runs under app_process over the boot class path, so it reaches the framework:
    CLASSPATH=/system/hassmic/settingsctl.dex app_process / Settingsctl system screen_off_timeout 60000
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dexasm import (Code, Program, VIRT, STATIC, STATIC_RANGE, AGET_OBJ, APUT_OBJ, ADD8,   # noqa: E402
                    IFGE, IFEQZ, IFNEZ, IFLT, STR, OBJ, CLS, CLSARR, STRARR, OBJARR)
import dexasm                                                                             # noqa: E402

# SELF: this dex's own static methods.  No helper takes more than five parameters - dexasm reads a code item's outs
# back as at most six and names at most four argument registers per invoke, the wide form taking consecutive ones.
SELF = [
    ("main", (STRARR,), "V"),
    ("put", (STR,), OBJ),                           # Settings.CALL_METHOD_PUT_* of a namespace; null for none
    ("prov", (), OBJ),                              # the settings provider's interface
    ("bundle", (OBJ,), OBJ),                        # the extras the provider reads: one named value
    ("putcall", (OBJ, STR, OBJ, OBJ, OBJ), "V"),    # IContentProvider.call of a put, naming the package
    ("sinv0", (STR, STR), OBJ),                     # a static no-argument method, by name
    ("field", (STR, STR), OBJ),                     # a public static field, by name
    ("fget", (OBJ, STR), OBJ),                      # a public instance field, by name
    ("cls", (STR,), CLS),                           # Class.forName, plus the primitive types it does not know
    ("zero", (), OBJ),                              # Integer.valueOf(0): the user argument wants an Object
    ("inv", (OBJ, STR, STRARR, OBJARR), OBJ),       # an instance method, by name
    ("names2", (), STRARR),                         # the String[] of class names inv wants, and the Object[] of
    ("names3", (STR, STR, STR), STRARR),            # arguments: the values keep their own types, so the count is
    ("names4", (STR, STR, STR, STR), STRARR),       # fixed per call rather than a loop over varargs
    ("vals2", (OBJ, OBJ), OBJARR),
    ("vals3", (STR, OBJ, OBJ), OBJARR),
    ("vals4", (OBJ, OBJ, OBJ, OBJ), OBJARR),
    ("bad", (STR,), "V"),                           # say so on stderr and be done with it
]

# Nothing of ours is named like a java.* key, so dexasm's shared tables serve as they are - cls.forName, cls.getm,
# cls.getf, cls.newi, obj.getcls, m.invoke, f.get, str.eq, println, sys.exit, int.value (Integer.valueOf), and the
# fields sys.err and int.TYPE (Class.forName has no name for a primitive).  Nothing extra needed:
METHODS = dict(dexasm.METHODS)

# the framework's own descriptors, which is what --framework looks a reflection up by; the strings the program hands
# to Class.forName are the source names of these classes, as reflection wants them
AMN = "Landroid/app/ActivityManagerNative;"        # what an app_process gets for ActivityManagerNative.getDefault()
IAM = "Landroid/app/IActivityManager;"             # ... and the interface it reaches Activity Manager over
ICP = "Landroid/content/IContentProvider;"         # the settings provider, once Activity Manager hands it over
BINDER, BUNDLE = "Landroid/os/Binder;", "Landroid/os/Bundle;"
IBINDER = "Landroid/os/IBinder;"

REFLECTED = [   # reached by name at run time, so nothing but a check against the firmware would notice a rename
    (AMN, "getDefault", [], True),
    (IAM, "getContentProviderExternal", [STR, "I", IBINDER], False),
    (ICP, "call", [STR, STR, STR, BUNDLE], False),
    (BINDER, "<init>", [], False),                 # the access token's class, and Bundle's constructor below
    (BUNDLE, "<init>", [], False),
    (BUNDLE, "putString", [STR, STR], False),      # BaseBundle's: --framework looks through superclasses
]
REFLECTED_FIELDS = [   # getField sees public fields only, instance ones as well as static
    ("Landroid/app/IActivityManager$ContentProviderHolder;", "provider", ICP),   # 5.1 keeps it nested in the interface
    ("Landroid/provider/Settings;", "CALL_METHOD_PUT_SYSTEM", STR),
    ("Landroid/provider/Settings;", "CALL_METHOD_PUT_SECURE", STR),
    ("Landroid/provider/Settings;", "CALL_METHOD_PUT_GLOBAL", STR),
    ("Landroid/provider/Settings$NameValueTable;", "VALUE", STR),
]

PROG = Program("LSettingsctl;", SELF, METHODS, reflected=REFLECTED, reflected_fields=REFLECTED_FIELDS)

USE = "usage: settingsctl <system|secure|global> <key> <value> [package]"
ERR_NS = "settingsctl: not one of system, secure, global"
ERR_NOPROV = "settingsctl: no settings provider for this user"
PKG = "android"                 # the framework package, which every Android gives to uid system: ours (device.conf DAEMON_USER)
SETTINGS = "android.provider.Settings"


def emit():
    m = []

    def main():
        # a=0 provider=1 pkg=2 method=3 key=4 args=5: the five in a row is what putcall's wide call wants; t=6.. .
        # Nothing carries on after a bad argument - bad() leaves no way back.
        c = Code(9, 1)
        c.array_length(6, 0)                                # len, for both checks below
        c.lit(7, 3)
        c.if2(IFLT, 6, 7, "use")                            # under three arguments there is nothing to write
        c.aget_at(8, 0, 0)
        c.invoke(STATIC, "put", [8])
        c.move_result(3, True)                              # method = put(a[0])
        c.ifz(IFNEZ, 3, "ns")
        c.const_string(8, ERR_NS)
        c.invoke(STATIC, "bad", [8])
        c.ret_void()
        c.label("use")
        c.const_string(8, USE)
        c.invoke(STATIC, "bad", [8])
        c.ret_void()
        c.label("ns")
        c.lit(7, 4)
        c.if2(IFGE, 6, 7, "load")                           # a fourth argument is the package to name
        c.const_string(2, PKG)
        c.goto_("have")
        c.label("load")
        c.aget_at(2, 0, 3)
        c.invoke(VIRT, "str.length", [2])                   # an empty fourth argument names nothing
        c.move_result(8)
        c.ifz(IFNEZ, 8, "have")
        c.const_string(2, PKG)
        c.label("have")
        c.invoke(STATIC, "prov", [])
        c.move_result(1, True)
        c.aget_at(4, 0, 1)                                  # key = a[1]
        c.aget_at(8, 0, 2)
        c.invoke(STATIC, "bundle", [8])                     # args = bundle(a[2]): the value to store
        c.move_result(5, True)
        c.invoke_range(STATIC_RANGE, "putcall", 1, 5)       # v1..v5: provider, pkg, method, key, args
        c.ret_void()
        m.append(("main", c))

    def put():                       # Settings.CALL_METHOD_PUT_*: the platform's own strings, not copies of them
        c = Code(6, 1)               # ns=0; t=1..
        for ns, fld in (("system", "CALL_METHOD_PUT_SYSTEM"), ("secure", "CALL_METHOD_PUT_SECURE"),
                        ("global", "CALL_METHOD_PUT_GLOBAL")):
            c.const_string(1, ns)
            c.invoke(VIRT, "str.eq", [0, 1])
            c.move_result(2)
            c.ifz(IFEQZ, 2, ns)      # not this namespace: try the next one
            c.const_string(3, SETTINGS)
            c.const_string(4, fld)
            c.invoke(STATIC, "field", [3, 4])
            c.move_result(5, True)
            c.ret(5, True)
            c.label(ns)
        c.const_4(5, 0)              # no namespace at all: main is the one that says so
        c.ret(5, True)
        m.append(("put", c))

    def prov():                      # the handle the platform's own settings command takes on the provider
        c = Code(11, 0)              # am=0 token=1 holder=2; t=3..
        c.const_string(3, "android.app.ActivityManagerNative")
        c.const_string(4, "getDefault")
        c.invoke(STATIC, "sinv0", [3, 4])
        c.move_result(0, True)
        c.const_string(3, "android.os.Binder")      # a token of our own: AMS books the external access under it
        c.invoke(STATIC, "cls", [3])
        c.move_result(3, True)
        c.invoke(VIRT, "cls.newi", [3])
        c.move_result(1, True)
        c.const_string(6, "settings")               # the settings authority's bucket, and user 0: our own
        c.invoke(STATIC, "zero", [])
        c.move_result(7, True)
        c.invoke(STATIC, "vals3", [6, 7, 1])
        c.move_result(5, True)                      # Object[]{"settings", 0, token}
        c.const_string(3, "java.lang.String")
        c.const_string(4, "int")
        c.const_string(8, "android.os.IBinder")
        c.invoke(STATIC, "names3", [3, 4, 8])
        c.move_result(9, True)                      # String[]{"java.lang.String", "int", "android.os.IBinder"}
        c.const_string(3, "getContentProviderExternal")
        c.invoke(STATIC, "inv", [0, 3, 9, 5])
        c.move_result(2, True)
        c.ifz(IFNEZ, 2, "got")
        c.const_string(3, ERR_NOPROV)
        c.invoke(STATIC, "bad", [3])                      # bad() leaves no way back; the null is only for the verifier
        c.const_4(3, 0)
        c.ret(3, True)
        c.label("got")
        c.const_string(3, "provider")               # IActivityManager$ContentProviderHolder.provider
        c.invoke(STATIC, "fget", [2, 3])
        c.move_result(10, True)
        c.ret(10, True)
        m.append(("prov", c))

    def bundle():  # the extras the provider reads: one value under the name it asks for
        c = Code(7, 1)  # value=0; b=1 name=2 names=3 vals=4; t=5..
        c.const_string(5, "android.os.Bundle")
        c.invoke(STATIC, "cls", [5])
        c.move_result(5, True)
        c.invoke(VIRT, "cls.newi", [5])
        c.move_result(1, True)
        c.const_string(5, SETTINGS + "$NameValueTable")
        c.const_string(6, "VALUE")# the key's own name, from the platform that reads it
        c.invoke(STATIC, "field", [5, 6])
        c.move_result(2, True)
        c.invoke(STATIC, "names2", [])
        c.move_result(3, True)
        c.invoke(STATIC, "vals2", [2, 0])
        c.move_result(4, True)
        c.const_string(5, "putString")
        c.invoke(STATIC, "inv", [1, 5, 3, 4])# Bundle.putString(String,String); its result is nothing
        c.move_result(6, True)
        c.ret(1, True)
        m.append(("bundle", c))

    def putcall():  # IContentProvider.call of a put - and the package named, which is the whole point
        c = Code(11, 5)  # provider=0 pkg=1 method=2 key=3 args=4; names=5 vals=6; t=7..
        c.const_string(7, "java.lang.String")
        c.move(8, 7, True)
        c.move(9, 7, True)  # three of the four take one: a register each wants it
        c.const_string(10, "android.os.Bundle")
        c.invoke(STATIC, "names4", [7, 8, 9, 10])
        c.move_result(5, True)
        c.invoke(STATIC, "vals4", [1, 2, 3, 4])
        c.move_result(6, True)  # Object[]{pkg, method, key, args}
        c.const_string(7, "call")
        c.invoke(STATIC, "inv", [0, 7, 5, 6])# the platform's command has null where pkg is
        c.move_result(8, True)
        c.ret_void()
        m.append(("putcall", c))

    def sinv0():  # a static no-argument method of a class named by string
        c = Code(8, 2)  # class=0 name=1; t=2..
        c.const_4(2, 0)
        c.new_array(3, 2, CLSARR)  # Class[0]: the method takes no parameters
        c.const_4(4, 0)
        c.new_array(5, 4, OBJARR)  # Object[0] to invoke it with
        c.invoke(STATIC, "cls", [0])
        c.move_result(6, True)
        c.invoke(VIRT, "cls.getm", [6, 1, 3])
        c.move_result(7, True)
        c.const_4(2, 0)  # a null receiver: it is static
        c.invoke(VIRT, "m.invoke", [7, 2, 5])
        c.move_result(4, True)
        c.ret(4, True)
        m.append(("sinv0", c))

    def field():  # a public static field of a class named by string
        c = Code(6, 2)  # class=0 name=1; t=2..
        c.invoke(STATIC, "cls", [0])
        c.move_result(2, True)
        c.invoke(VIRT, "cls.getf", [2, 1])
        c.move_result(3, True)
        c.const_4(4, 0)  # a null object: it is static
        c.invoke(VIRT, "f.get", [3, 4])
        c.move_result(5, True)
        c.ret(5, True)
        m.append(("field", c))

    def fget():  # a public instance field of an object we were handed
        c = Code(5, 2)  # object=0 name=1; t=2..
        c.invoke(VIRT, "obj.getcls", [0])
        c.move_result(2, True)
        c.invoke(VIRT, "cls.getf", [2, 1])
        c.move_result(3, True)
        c.invoke(VIRT, "f.get", [3, 0])
        c.move_result(4, True)
        c.ret(4, True)
        m.append(("fget", c))

    def cls():  # Class.forName, which knows no primitive types
        c = Code(5, 1)  # name=0; t=1..
        c.const_string(1, "int")
        c.invoke(VIRT, "str.eq", [0, 1])
        c.move_result(2)
        c.ifz(IFEQZ, 2, "nf")
        c.sget_obj(3, "int.TYPE")
        c.ret(3, True)
        c.label("nf")
        c.invoke(STATIC, "cls.forName", [0])
        c.move_result(4, True)
        c.ret(4, True)
        m.append(("cls", c))

    def zero():  # Integer.valueOf(0): getContentProviderExternal wants a boxed user id
        c = Code(2, 0)
        c.const_4(0, 0)
        c.invoke(STATIC, "int.value", [0])
        c.move_result(1, True)
        c.ret(1, True)
        m.append(("zero", c))

    def inv():  # an instance method by name: the framework's interfaces are not on our class path
        c = Code(10, 4)  # object=0 name=1 param names=2 arg values=3; t=4..
        c.array_length(4, 2)                               # len = param names.length
        c.new_array(5, 4, CLSARR)                          # Class[] of the same length
        c.const_4(6, 0)                                    # i
        c.label("ld")
        c.if2(IFGE, 6, 4, "go")
        c.aget(7, 2, 6, AGET_OBJ)                          # names[i]
        c.invoke(STATIC, "cls", [7])                       # ... as a Class: forName has no name for a primitive
        c.move_result(7, True)
        c.aput(7, 5, 6, APUT_OBJ)                          # cs[i] = it
        c.binop_lit8(ADD8, 6, 6, 1)
        c.goto_("ld")
        c.label("go")
        c.invoke(VIRT, "obj.getcls", [0])
        c.move_result(7, True)
        c.invoke(VIRT, "cls.getm", [7, 1, 5])
        c.move_result(8, True)
        c.invoke(VIRT, "m.invoke", [8, 0, 3])
        c.move_result(9, True)
        c.ret(9, True)
        m.append(("inv", c))

    def names2():  # String[] of class names and Object[] of arguments: each in the shape the two
        c = Code(4, 0)  # array-taking helpers want, filled literally because a dex has no varargs
        c.const_4(0, 2)
        c.new_array(1, 0, STRARR)
        c.const_string(2, "java.lang.String")
        c.const_4(0, 0)
        c.aput(2, 1, 0, APUT_OBJ)
        c.const_4(0, 1)
        c.aput(2, 1, 0, APUT_OBJ)
        c.ret(1, True)
        m.append(("names2", c))

    def names3():
        c = Code(5, 3)  # three names=0..2; t=3..
        c.const_4(3, 3)
        c.new_array(4, 3, STRARR)
        for i in range(3):
            c.const_4(3, i)
            c.aput(i, 4, 3, APUT_OBJ)
        c.ret(4, True)
        m.append(("names3", c))

    def names4():
        c = Code(6, 4)  # four names=0..3; t=4..
        c.const_4(4, 4)
        c.new_array(5, 4, STRARR)
        for i in range(4):
            c.const_4(4, i)
            c.aput(i, 5, 4, APUT_OBJ)
        c.ret(5, True)
        m.append(("names4", c))

    def vals2():
        c = Code(4, 2)  # two values=0..1; t=2..
        c.const_4(2, 2)
        c.new_array(3, 2, OBJARR)
        for i in range(2):
            c.const_4(2, i)
            c.aput(i, 3, 2, APUT_OBJ)
        c.ret(3, True)
        m.append(("vals2", c))

    def vals3():
        c = Code(5, 3)  # three values=0..2; t=3..
        c.const_4(3, 3)
        c.new_array(4, 3, OBJARR)
        for i in range(3):
            c.const_4(3, i)
            c.aput(i, 4, 3, APUT_OBJ)
        c.ret(4, True)
        m.append(("vals3", c))

    def vals4():
        c = Code(6, 4)  # four values=0..3; t=4..
        c.const_4(4, 4)
        c.new_array(5, 4, OBJARR)
        for i in range(4):
            c.const_4(4, i)
            c.aput(i, 5, 4, APUT_OBJ)
        c.ret(5, True)
        m.append(("vals4", c))

    def bad():  # say it on stderr and be done: an exit code of 2 says a bad argument
        c = Code(4, 1)  # message=0; t=1..
        c.sget_obj(1, "sys.err")
        c.invoke(VIRT, "println", [1, 0])
        c.const_4(2, 2)
        c.invoke(STATIC, "sys.exit", [2])
        c.ret_void()  # never reached; the verifier wants a way out all the same
        m.append(("bad", c))

    for f in (main, put, prov, bundle, putcall, sinv0, field, fget, cls, zero,
              inv, names2, names3, names4, vals2, vals3, vals4, bad):
        f()
    assert len(m) == len(SELF), [n for n, _ in m]
    return m


def main():
    dexasm.cli(PROG, emit, __file__, "settingsctl.dex")


if __name__ == "__main__":
    main()
