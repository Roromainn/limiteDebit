"""Icône près de l'horloge."""
import pystray
from PIL import Image, ImageDraw


def creer_icone(actions):
    """Les clics sont transmis à la fenêtre par la file `actions`."""
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    d.ellipse((0, 0, 63, 63), fill=(30, 110, 200))
    d.polygon([(14, 30), (32, 10), (32, 30)], fill="white")
    d.polygon([(50, 34), (32, 54), (32, 34)], fill="white")
    menu = pystray.Menu(
        pystray.MenuItem("Ouvrir", lambda: actions.put("ouvrir"), default=True),
        pystray.MenuItem("Quitter (retire les limites)", lambda: actions.put("quitter")),
    )
    icone = pystray.Icon("limiteur", image, "Limiteur de débit", menu)
    icone.run_detached()
    return icone
