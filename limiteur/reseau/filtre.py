"""Construction du filtre WinDivert."""

COUT_MAX = 100  # WinDivert limite la longueur d'un filtre


def filtre_ports(cles):
    """Filtre limité aux ports locaux donnés {(proto, port)} ; None si aucun.

    Le reste du trafic (dont le VPN) n'est jamais intercepté. Au-delà de COUT_MAX, les
    ports les plus proches sont fusionnés en plages (les paquets en trop sont
    simplement réémis sans limite).
    """
    plages = [[proto, port, port] for proto, port in sorted(cles)]
    while sum(1 if a == b else 2 for _, a, b in plages) > COUT_MAX:
        i = min((i for i in range(len(plages) - 1) if plages[i][0] == plages[i + 1][0]),
                key=lambda i: plages[i + 1][1] - plages[i][2])
        plages[i][2] = plages.pop(i + 1)[2]
    if not plages:
        return None

    def cote(sens, champ):
        tests = [f"{p}.{champ} == {a}" if a == b else f"({p}.{champ} >= {a} and {p}.{champ} <= {b})"
                 for p, a, b in plages]
        return f"({sens} and ({' or '.join(tests)}))"

    return f"not loopback and ({cote('outbound', 'SrcPort')} or {cote('inbound', 'DstPort')})"
