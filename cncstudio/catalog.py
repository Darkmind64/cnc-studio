# SPDX-License-Identifier: GPL-2.0-only
"""Plain names and one line for each CAM tool of the engine. A tool not
listed here (new one from upstream) shows under its own name."""
from .i18n import T

CATEGORIES = [
    ("mill", "Usiner", "Machining"),
    ("shape", "Créer une forme", "Create a shape"),
    ("edit", "Transformer", "Transform"),
    ("image", "Images et gravure", "Images and engraving"),
    ("path", "Nettoyer le parcours", "Clean up the path"),
    ("more", "Avancé", "Advanced"),
]
# name of the engine: category, needs a selection, fr, en, text fr, text en
TOOLS = {
 "Profile": ("mill", 1, "Contour", "Profile", "Suit le tracé à l'extérieur ou à l'intérieur, décalé du rayon de la fraise.", "Follows the outline outside or inside, offset by the tool radius."),
 "Pocket": ("mill", 1, "Poche", "Pocket", "Vide l'intérieur d'une forme fermée.", "Clears the inside of a closed shape."),
 "Cut": ("mill", 1, "Découpe en profondeur", "Cut to depth", "Répète le tracé par passes jusqu'à la profondeur voulue.", "Repeats the path in passes down to the depth."),
 "Drill": ("mill", 1, "Perçage", "Drill", "Perce au centre ou le long des tracés sélectionnés.", "Drills at the centre or along the selected paths."),
 "Tabs": ("mill", 1, "Attaches", "Tabs", "Laisse des ponts pour que la pièce ne se détache pas.", "Leaves bridges so the part does not come loose."),
 "Offset": ("mill", 1, "Poche ou contour avec îlots", "Pocket or profile with islands", "Contours successifs qui évitent les zones à conserver.", "Successive outlines around the areas to keep."),
 "Island": ("mill", 1, "Marquer comme îlot", "Mark as island", "Zone à ne pas usiner dans une poche.", "Area left untouched in a pocket."),
 "Flatten": ("mill", 0, "Surfaçage", "Surfacing", "Aplanit une zone rectangulaire.", "Flattens a rectangular area."),
 "Helical": ("mill", 0, "Descente hélicoïdale", "Helical descent", "Descend en spirale pour ouvrir un trou.", "Spirals down to open a hole."),
 "Trochoidal": ("mill", 1, "Usinage trochoïdal", "Trochoidal milling", "Avance en petites boucles pour ménager la fraise.", "Small loops that spare the tool."),
 "Adaptive": ("mill", 1, "Poche adaptative", "Adaptive pocket", "Vide une poche avec un effort constant.", "Clears a pocket with a constant load."),
 "V-Carve": ("mill", 1, "Gravure en V", "V-carving", "Creuse des formes ou des lettres avec une pointe, plus profond là où elles sont larges. Aussi pour l'incrustation.", "Carves shapes or letters with a V-bit, deeper where they are wide. Also for inlays."),
 "Voronoi": ("mill", 1, "Séparer des formes voisines", "Part neighbouring shapes", "Un seul passage à mi-distance entre les formes, comme pour isoler des pistes.", "A single cut halfway between the shapes, as to isolate tracks."),
 "Rotary turn": ("mill", 0, "Tournage sur 4e axe", "Turning on the 4th axis", "Réduit le diamètre d'un brut rond.", "Reduces the diameter of round stock."),
 "SimpleLine": ("shape", 0, "Ligne", "Line", "Un segment entre deux points.", "A segment between two points."),
 "SimpleRectangle": ("shape", 0, "Rectangle", "Rectangle", "Un rectangle, coins arrondis en option.", "A rectangle, with optional round corners."),
 "SimpleArc": ("shape", 0, "Arc", "Arc", "Un arc ou un cercle par centre et rayon.", "An arc or circle from centre and radius."),
 "SimpleDrill": ("shape", 0, "Trou unique", "Single hole", "Un perçage à une position donnée.", "One hole at a position."),
 "Text": ("shape", 0, "Texte", "Text", "Écrit avec une police TTF, OTF ou SHX.", "Text in a TTF, OTF or SHX font."),
 "Box": ("shape", 0, "Boîte à emboîter", "Finger-joint box", "Les faces d'une boîte à tenons.", "The faces of a box with finger joints."),
 "Bowl": ("shape", 0, "Cuvette", "Bowl", "Une demi-sphère creusée.", "A hollow half sphere."),
 "involuteGear": ("shape", 0, "Engrenage", "Gear", "Une roue dentée à développante.", "An involute gear."),
 "Jigsaw": ("shape", 0, "Puzzle", "Jigsaw", "Découpe d'un puzzle.", "The cuts of a jigsaw puzzle."),
 "Marker for manual drilling": ("shape", 0, "Repère de perçage", "Drill marks", "Marque au laser l'endroit à percer à la main.", "Laser marks for drilling by hand."),
 "SimpleTranslate": ("edit", 1, "Déplacer", "Move", "Déplace ou recopie les blocs sélectionnés.", "Moves or repeats the selected blocks."),
 "SimpleRotate": ("edit", 1, "Tourner", "Rotate", "Tourne ou recopie autour d'un centre.", "Rotates or repeats around a centre."),
 "Scaling": ("edit", 1, "Changer l'échelle", "Scale", "Agrandit ou réduit sur chaque axe.", "Enlarges or shrinks along each axis."),
 "Center": ("edit", 1, "Repère au centre", "Mark the centre", "Trouve le centre de l'encombrement.", "Finds the centre of the bounding box."),
 "Tile": ("edit", 1, "Recopier en grille", "Tile", "Lignes et colonnes de copies.", "Rows and columns of copies."),
 "Random": ("edit", 1, "Copies aléatoires", "Random copies", "Copies à positions aléatoires.", "Copies at random places."),
 "Direction": ("edit", 1, "Sens d'usinage", "Cut direction", "En avalant ou en opposition.", "Climb or conventional."),
 "Reverse": ("edit", 1, "Inverser le sens", "Reverse", "Parcourt le tracé à l'envers.", "Runs the path backwards."),
 "Difference": ("edit", 1, "Soustraire", "Subtract", "Retire une forme d'une autre.", "Removes a shape from another."),
 "Intersection": ("edit", 1, "Intersection", "Intersection", "Garde la partie commune.", "Keeps the common part."),
 "Heightmap": ("image", 0, "Relief depuis une image", "Relief from an image", "Le gris donne la profondeur.", "Grey levels give the depth."),
 "Halftone": ("image", 0, "Trame de points", "Halftone", "Une photo en points de tailles variées.", "A photo as dots of varied sizes."),
 "Pyrograph": ("image", 0, "Pyrogravure", "Pyrography", "Vitesse variable selon l'image.", "Speed follows the image."),
 "Sketch": ("image", 0, "Croquis", "Sketch", "Une image en traits libres.", "An image in loose strokes."),
 "Function": ("image", 0, "Courbe d'une formule", "Plot a formula", "Trace une fonction.", "Plots a function."),
 "Hilbert": ("image", 0, "Courbe de Hilbert", "Hilbert curve", "Motif de remplissage.", "A filling pattern."),
 "Spirograph": ("image", 0, "Spirographe", "Spirograph", "Rosaces.", "Rosettes."),
 "Zig-Zag": ("image", 0, "Zigzag", "Zigzag", "Lignes en aller-retour.", "Lines back and forth."),
 "Midi2CNC": ("image", 0, "Musique MIDI", "MIDI music", "Fait jouer un morceau aux moteurs.", "Plays a tune on the motors."),
 "ArcFit": ("path", 1, "Convertir en arcs", "Fit arcs", "Remplace des petits segments par des arcs.", "Replaces small segments by arcs."),
 "Linearize": ("path", 1, "Convertir en segments", "Linearize", "Remplace les arcs par des segments.", "Replaces arcs by segments."),
 "ClosePath": ("path", 1, "Fermer le tracé", "Close the path", "Relie la fin au début.", "Joins the end to the start."),
 "FlatPath": ("path", 1, "Aplatir le tracé", "Flatten the path", "Supprime les variations de Z.", "Removes the Z changes."),
 "DragKnife": ("path", 1, "Couteau tangentiel", "Drag knife", "Ajoute les pivots de lame dans les angles.", "Adds the swivels in the corners."),
 "LaserCut": ("path", 1, "Réglages laser", "Laser settings", "Mode, avance et puissance du laser.", "Mode, feed and power of the laser."),
 "Inkscape": ("path", 0, "Fichier Inkscape", "Inkscape file", "Corrige un G-code produit par Inkscape.", "Fixes a G-code made by Inkscape."),
 "Slice Mesh": ("more", 0, "Trancher un modèle 3D", "Slice a 3D model", "Couches d'un fichier STL ou PLY.", "Layers of an STL or PLY file."),
 "stl3DSlicer": ("more", 0, "Usiner un modèle 3D", "Machine a 3D model", "Ébauche et finition d'un STL.", "Roughing and finishing of an STL."),
 "Trochoid_Path": ("more", 1, "Trochoïde le long d'un tracé", "Trochoid along a path", "Contour en boucles.", "A profile in loops."),
 "Trochoidal 3D": ("more", 1, "Trochoïde 3D", "3D trochoid", "Boucles avec descente progressive.", "Loops with a gradual descent."),
}
# Unfinished in bCNC and needs OpenCV; needs a laser setting not offered here
HIDDEN = {"Adaptive", "LaserCut"}


# Closed or open paths that take a depth
SHAPES = "SimpleLine", "SimpleRectangle", "SimpleArc"
# An empty value here crashes the tool or never ends
REQUIRED = {"SimpleDrill": ("depth", "peck", "drillFeed"),
            "Trochoidal 3D": ("diam",), "Slice Mesh": ("file",),
            "stl3DSlicer": ("file",), "Heightmap": ("File",),
            "Halftone": ("File",), "Pyrograph": ("File",),
            "Sketch": ("File",), "Midi2CNC": ("File",),
            "Text": ("FontFile",)}
TWO = {"Intersection"}  # work on two blocks
FONTS = (r"C:\Windows\Fonts\arial.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


def info(tool):
    """category, needs selection, name, text of a tool of the engine"""
    e = TOOLS.get(tool.name)
    if e is None:
        doc = " ".join((tool.__doc__ or "").split())
        return "more", 0, tool.name, doc
    return e[0], bool(e[1]), T(e[2], e[3]), T(e[4], e[5])


def categories():
    return [(k, T(fr, en)) for k, fr, en in CATEGORIES]
