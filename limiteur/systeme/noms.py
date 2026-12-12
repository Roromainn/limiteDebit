"""Nom affiché d'une application à partir du chemin de son exe (Windows)."""
import ctypes
import functools
import ntpath
import os
import re


def _norm(chemin):
    return ntpath.normcase(ntpath.normpath(chemin.strip().strip('"')))


def nettoyer(nom):
    """'Mozilla Firefox (x64 fr)' -> 'Mozilla Firefox', '7-Zip 24.08' -> '7-Zip'."""
    nom = re.sub(r"\s*\((x64|x86|64[- ]?bits?|32[- ]?bits?)[^)]*\)", "", nom, flags=re.I)
    nom = re.sub(r"\s+(version\s+)?v?\d+(\.\d+)+.*$", "", nom, flags=re.I)
    return nom.strip()


@functools.lru_cache(maxsize=None)
def installees():
    """[(dossier, nom)] des programmes installés, dossiers les plus précis d'abord."""
    import winreg

    trop_larges = re.compile(r"^[a-z]:\\?$|\\(program files( \(x86\))?|windows|system32|common files|"
                             r"appdata\\(local|roaming)|programs|users\\[^\\]+)$")
    resultat = {}
    base = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    for ruche in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for vue in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                cle = winreg.OpenKey(ruche, base, 0, winreg.KEY_READ | vue)
            except OSError:
                continue
            for i in range(winreg.QueryInfoKey(cle)[0]):
                try:
                    with winreg.OpenKey(cle, winreg.EnumKey(cle, i)) as sous:
                        nom = winreg.QueryValueEx(sous, "DisplayName")[0]
                        dossier = _norm(winreg.QueryValueEx(sous, "InstallLocation")[0]).rstrip("\\")
                except OSError:
                    continue
                if nom and dossier not in ("", ".") and not trop_larges.search(dossier):
                    # plusieurs entrées dans le même dossier : on garde le nom le plus court
                    if dossier not in resultat or len(nom) < len(resultat[dossier]):
                        resultat[dossier] = nom
    return sorted(resultat.items(), key=lambda e: -len(e[0]))


def infos_version(chemin):
    """ProductName et FileDescription inscrits dans l'exe."""
    v = ctypes.windll.version
    taille = v.GetFileVersionInfoSizeW(chemin, None)
    if not taille:
        return {}
    tampon = ctypes.create_string_buffer(taille)
    if not v.GetFileVersionInfoW(chemin, 0, taille, tampon):
        return {}
    ptr, n = ctypes.c_void_p(), ctypes.c_uint()

    def lire(cle):
        ok = v.VerQueryValueW(tampon, cle, ctypes.byref(ptr), ctypes.byref(n))
        return ptr.value if ok and n.value else None

    langues = []
    if lire("\\VarFileInfo\\Translation"):
        mots = (ctypes.c_ushort * 2).from_address(ptr.value)
        langues.append(f"{mots[0]:04x}{mots[1]:04x}")
    langues += ["040904b0", "040904e4", "000004b0"]
    infos = {}
    for champ in ("ProductName", "FileDescription"):
        for langue in langues:
            if lire(f"\\StringFileInfo\\{langue}\\{champ}"):
                infos[champ] = ctypes.wstring_at(ptr.value).strip()
                break
    return infos


def _produit(infos):
    """ProductName, sauf s'il désigne Windows lui-même (dans n'importe quelle langue)."""
    produit = infos.get("ProductName", "")
    # « Système d'exploitation Microsoft® Windows® » : partagé par des dizaines de composants
    return "" if re.search(r"microsoft.{0,3}windows", produit, re.I) else produit


def _nom_voisin(chemin):
    """Pour un exe sans nom : le produit commun aux autres exe du même dossier."""
    # seulement les programmes auxiliaires : un dossier comme .local\\bin mêle des applis sans lien
    if not re.search(r"crash|helper|handler|updat", ntpath.basename(chemin), re.I):
        return ""
    if "\\windows\\" in _norm(chemin) + "\\":
        return ""
    dossier = ntpath.dirname(chemin)
    try:
        exes = [f for f in os.listdir(dossier) if f.lower().endswith(".exe")]
    except OSError:
        return ""
    produits = {nettoyer(_produit(infos_version(ntpath.join(dossier, f)))) for f in exes[:40]}
    produits = {p for p in produits if p and not p.lower().endswith(".exe")}
    return produits.pop() if len(produits) == 1 else ""


def _nom_paquet(chemin):
    """Application du Microsoft Store : ...\\WindowsApps\\Editeur.Nom_version_...\\"""
    m = re.search(r"\\WindowsApps\\([^\\_]+)_", chemin, re.I)
    return m.group(1).split(".")[-1] if m else ""


@functools.lru_cache(maxsize=None)
def nom_affiche(chemin, exe):
    if not chemin:
        return exe
    c = _norm(chemin)
    try:
        for dossier, nom in installees():
            if c.startswith(dossier + "\\"):
                return nettoyer(nom) or exe
        infos = infos_version(chemin)
        nom = nettoyer(_produit(infos) or infos.get("FileDescription", ""))
        # « cowork-svc.exe » ou « crashpad_handler » ne sont pas des noms d'application
        if not nom or nom.lower() in (exe.lower(), exe.lower().removesuffix(".exe")):
            nom = _nom_paquet(chemin) or _nom_voisin(chemin) or nom.removesuffix(".exe")
    except (OSError, AttributeError, ImportError):
        return exe
    return nom or exe
