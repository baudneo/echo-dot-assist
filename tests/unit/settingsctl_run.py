#!/usr/bin/env python3
"""Runs scripts/device/settingsctl.dex on the PC with tests/unit/dexrun.py's Dalvik interpreter, against fakes of what
its reflection reaches: ActivityManagerNative.getDefault, the Activity Manager that hands over the settings provider,
that provider's call(), and Bundle.  What it checks is what ring_band.c relies on and what Android 5.1 refused without
it: a write of one namespace's CALL_METHOD_PUT_* string, with a non-null calling package named - by default "android",
the package uid system is known by, where the platform's own settings command passes null and AppOps says
"null from uid 1000 not allowed to perform WRITE_SETTINGS".  The key the value goes under is read off
Settings$NameValueTable, so the provider gets what it asks for.  The reflected names are tools/mksettingsctl.py's lists,
which --framework checks against rook's firmware."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dexrun                                                  # noqa: E402
from dexrun import ROOT                                        # noqa: E402
import mksettingsctl as mk                                     # noqa: E402  (dexrun put tools/ on the path)

DEX = os.path.join(ROOT, "scripts", "device", "settingsctl.dex")

# what Android's Settings class holds and what its provider reads the value under.  The dex reads both off the platform
# rather than copying them, so these are what it is expected to have found there.
CONSTANTS = {
    "CALL_METHOD_PUT_SYSTEM": "PUT_system",
    "CALL_METHOD_PUT_SECURE": "PUT_secure",
    "CALL_METHOD_PUT_GLOBAL": "PUT_global",
    "VALUE": "value",
}


class Fake:
    env = None                                                 # the JavaEnv of the run, set by it

    def log(self, *what):
        self.env.log.append(what)


class Bundle(Fake):                                            # the extras the provider reads
    JAVA = "android.os.Bundle"

    def __init__(self):
        self.named = {}

    def putString(self, name, value):                          # noqa: N802 (the Java name)
        assert name == CONSTANTS["VALUE"], f"a value put under {name!r}, not the provider's own key"
        self.named[name] = value


class Binder(Fake):                                            # the token Activity Manager books the access under
    JAVA = "android.os.Binder"

    def __init__(self):
        self.log("token")


class Provider(Fake):                                          # android.content.IContentProvider, as AMS hands it over
    JAVA = "android.content.IContentProvider"

    def call(self, pkg, method, key, args):
        assert isinstance(args, Bundle), f"a provider call whose extras are {args!r}"
        self.env.call_ = (pkg, method, key, dict(args.named))
        self.log("call", pkg, method, key, dict(args.named))


class Holder(Fake):                                            # IActivityManager$ContentProviderHolder, of 5.1
    JAVA = "android.app.IActivityManager$ContentProviderHolder"

    def __init__(self, provider):
        self.provider = provider                               # the public field the dex asks for by name


class ActivityManager(Fake):                                   # what getDefault returns: IActivityManager's implementation
    JAVA = "com.android.server.am.ActivityManagerService"
    AS = ("Landroid/app/IActivityManager;",)

    def getContentProviderExternal(self, authority, user, token):   # noqa: N802
        assert authority == "settings", authority
        assert user == 0, user                                 # the user we run as, which is the settings user here
        self.env.got = (authority, user)
        self.log("provider", authority, user)
        return self.env.holder


class JavaEnv(dexrun.JavaEnv):
    CLASSES = (Bundle, Binder, Provider, Holder, ActivityManager)
    NAMES = ("android.app.ActivityManagerNative", "android.provider.Settings",
             "android.provider.Settings$NameValueTable", "android.os.IBinder")

    def __init__(self, give=True):
        super().__init__(mk.PROG)
        Fake.env = self
        self.log, self.call_, self.got = [], None, None
        self.ams = ActivityManager()
        self.holder = Holder(Provider()) if give else None     # null: what AMS answers when there is no such provider

    def static_call(self, cls, name, args):
        if (cls, name) == ("android.app.ActivityManagerNative", "getDefault"):
            assert not args, args
            return self.ams
        return super().static_call(cls, name, args)

    def call(self, key, args):
        if key == "f.get":                                     # Field.get: Settings' constants of a class (read from
            fld, obj = args                                    # null), and the provider out of the holder
            if isinstance(obj, Holder):
                return obj.provider
            assert isinstance(obj, dexrun.Zero), f"a static field read from {obj!r}"
            assert fld.name in CONSTANTS, f"{fld.name}: not a constant this test carries"
            return CONSTANTS[fld.name]
        return super().call(key, args)


def run(argv, give=True):
    """one settingsctl: what it wrote through the provider, where it said something instead, and how it left"""
    env, code = JavaEnv(give), 0
    try:
        RUN.run(env, "main", [list(argv)])
    except dexrun.Exit as e:
        code = e.args[0]
    return env, code



def main():
    global RUN
    RUN = dexrun.Dex(open(DEX, "rb").read(), mk.PROG)
    check = dexrun.Checks()

    env, code = run(["system", "screen_off_timeout", "300000"])
    check(code == 0, f"writes and leaves {code}, not with an error")
    check(env.got == ("settings", 0), "asked Activity Manager for the settings provider of user 0")
    check(("token",) in env.log, "with a token of its own, which is what AMS books an external access under")
    check(env.call_ == ("android", "PUT_system", "screen_off_timeout", {"value": "300000"}),
          f"IContentProvider.call wrote {env.call_}: PUT_system of that key, with a package named")

    for ns, want in (("secure", "PUT_secure"), ("global", "PUT_global")):
        env, code = run([ns, "hassmic_test_key", "7"])
        check(code == 0 and env.call_ == ("android", want, "hassmic_test_key", {"value": "7"}),
              f"{ns}: {want} of that key and value")

    env, code = run(["system", "screen_off_timeout", "60000", "com.android.settings"])
    check(code == 0 and env.call_[0] == "com.android.settings",
          "a fourth argument names the package instead, which is what a write for another uid's app needs")

    env, code = run(["system", "screen_off_timeout", "60000", ""])
    check(code == 0 and env.call_[0] == "android",
          "an empty fourth argument names nothing: the default stands rather than a null package")

    # the null this whole helper exists to avoid: nothing may reach the provider without a calling package
    seen = [e for e in env.log if e[0] == "call"]
    check(len(seen) == 1 and seen[0][1] not in (None, ""), f"the provider saw the package {seen[0][1]!r}")


    for arg in ("screen", "SCREEN", ""):
        env, code = run([arg, "screen_off_timeout", "1000"])
        check(code == 2 and env.err[-1:] == [mk.ERR_NS] and env.call_ is None,
              f"{arg!r}: says it is no namespace and writes nothing")

    for argv in (["system", "screen_off_timeout"], ["system"], []):
        env, code = run(argv)
        check(code == 2 and env.err[-1:] == [mk.USE] and env.call_ is None,
              f"{' '.join(argv)!r:34}: the usage line and nothing written")

    env, code = run(["system", "screen_off_timeout", "1000"], give=False)
    check(code == 2 and env.err[-1:] == [mk.ERR_NOPROV] and env.call_ is None,
          "no provider handed over: says so rather than calling on a null")

    check.done("settingsctl.dex: namespace, key, value and named package as Android 5.x needs them")


if __name__ == "__main__":
    main()

