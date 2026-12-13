# Topologie animable : prototype de transfert de topologie

*Mis à jour le 13 décembre 2026. Testé sur un seul personnage, le viking (`outputs/a8aafa945a2b406e8e78c7ea94e01b80`).*

## En bref

- **Le problème.** TRELLIS et Hi3D produisent une surface dense dont les sommets ne sont pas organisés pour l'animation. Il manque les boucles de polygones autour des yeux, de la bouche, des épaules, des coudes, des doigts et des genoux, et ce sont elles qui permettent à la peau de bien se plier.
- **La solution choisie.** Au lieu de remailler le modèle généré, on part d'un maillage humain propre (MakeHuman, licence CC0) qui possède déjà ces boucles. On le déforme pour qu'il épouse le personnage généré, puis on y transfère la texture.
- **Où on en est.** Une seule commande transforme un modèle généré en personnage de 53 514 sommets, uniquement en quads, texturé et doté des boucles d'animation, en environ 3 min 30. Le corps et les mains sont corrects. Le visage, les cheveux et les accessoires restent à améliorer.
- **Pas encore fait.** Rien n'est intégré à l'interface de Studio, et le personnage n'a pas encore de squelette.

## 1. Ce qui existait dans TRELLIS Studio (v3.20.0)

| Brique | Fichier | Rôle | Limite pour l'animation |
|---|---|---|---|
| Génération TRELLIS et Hi3D | `generation_profiles.py` | Transforme une image en modèle 3D texturé. Le viking, généré avec le profil « High Detail (Props) », compte 220 687 sommets et 275 564 triangles. | Les triangles suivent la forme, jamais l'anatomie. |
| Réduction low-poly | `hi3d_lowpoly.py` (LODTailor) | Diminue le nombre de triangles. | Ne crée aucune boucle. |
| Finition « Character 05 » | `native_game_finish.py` | Enchaîne QuadDC (reconstruction CuMesh), WTiVo (fermeture), LODTailor, dépliage UV et bake des normales. Donne un maillage de jeu propre et léger. | Maillage régulier, mais qui ignore où sont les yeux et les coudes. |
| Rig automatique | UniRig | Génère le squelette. | Bon squelette, mais sans boucles la peau se déforme mal aux articulations. |
| Repères manuels | `rig_landmarks.py` | 12 repères : menton, bassin, épaules, coudes, poignets, genoux, chevilles. | Rien pour le visage ni pour les mains. |
| Détecteur de visage | `face_projection.py`, runtime Pixal3D | YuNet (OpenCV) trouve les yeux, le nez et la bouche. | Installation optionnelle (`Install Pixal3D.cmd --face-only`), absente sur ce poste. |
| Blender | `studio_import.find_blender` | Trouve Blender pour les bakes. | — |

Aucun de ces outils ne garantit les boucles. Les remailleurs automatiques (QuadDC ici, QuadriFlow ou Instant Meshes ailleurs) produisent des quads réguliers qui suivent la courbure du modèle, pas son anatomie.

## 2. L'approche choisie : transférer une topologie propre

Le principe tient en trois étapes :

1. **Un maillage de base** modélisé à la main, qui a déjà les bonnes boucles.
2. **Le recalage.** On déforme ce maillage de base pour qu'il épouse le personnage généré, sans toucher à ses polygones : il garde le même nombre de sommets, les mêmes boucles et les mêmes UV.
3. **Le transfert de texture.** La couleur du personnage généré est projetée sur les UV du maillage de base.

**Le maillage de base retenu** est le fichier `base.obj` de MakeHuman (groupe `body`), copié dans [makehuman_base.obj](makehuman_base.obj) :

- **Licence :** CC0, c'est-à-dire domaine public (vérifiée dans le `LICENSE.md` du dépôt makehumancommunity/makehuman). On peut donc le livrer avec Studio.
- **Maillage :** 13 380 sommets et 13 378 quads (aucun triangle), surface fermée, UV dépliées, pose en A.
- **Articulations :** il contient la position de chaque articulation (yeux, bouche, mâchoire, chaque phalange des doigts, etc.).
- **Densité :** une subdivision donne 53 514 sommets, l'équivalent de « Hi3D lite ».

Comme tous les résultats partagent la même topologie, tout ce qu'on prépare une seule fois sur le maillage de base (squelette, poids de skinning, expressions) pourra servir pour chaque personnage (voir 5.6).

## 3. Ce qui existe maintenant : le prototype

### Utilisation

Depuis `retopo_proto\` :

```
..\.venv\Scripts\python.exe run.py ..\outputs\<id>\model.glb out_<nom>
```

Il faut l'environnement Python de Studio (numpy, scipy, trimesh, OpenCV) et Blender 5.2, installé dans `C:\Program Files\Blender Foundation\Blender 5.2\blender.exe` (chemin écrit en dur dans `run.py`).

Les résultats arrivent dans `out_<nom>\` :

- **`character.glb`** : le personnage subdivisé (53 514 sommets), avec une texture de 4096 px et deux globes oculaires séparés. Il s'ouvre dans Blender, Unity, Godot, etc.
- **`character.blend`** contient trois objets :
  - **`Character_base_cage`** : le maillage de base (13 380 sommets) avec un modificateur Subdivision (niveau 1 dans la vue, 2 au rendu). **C'est l'objet à rigger et à animer.**
  - **`Character`** : la version subdivisée, identique au GLB.
  - **`Generated_source`** : le modèle d'origine, décalé sur le côté pour comparer.
- **`basecolor.png`** et **`eyes.png`** : les textures.
- **`work\`** : les fichiers intermédiaires (`fitted_tps.obj`, `fitted.obj`, `fitted_sub.obj`, `fitted_sub_refined.obj`, `weight.npy`, `hands.npy`, `eyes.json`, images de détection du visage).

### Les étapes (durées mesurées sur le viking)

| Étape | Script | Durée | Ce qu'elle fait |
|---|---|---|---|
| 1. Recalage | [fit.py](fit.py) | ~60 s | Déforme le maillage de base sur le personnage (détails ci-dessous). |
| 2. Subdivision | [subdivide.py](subdivide.py) (Blender) | ~10 s | Subdivision Catmull-Clark : de 13 380 à 53 514 sommets. |
| 3. Ajustement fin | [refine.py](refine.py) | ~65 s | Replaque la version subdivisée sur la surface d'origine, car la subdivision rétrécit légèrement les formes. |
| 4. Texture et export | [bake_export.py](bake_export.py) (Blender) et [fill_misses.py](fill_misses.py) | ~65 s | Transfère les couleurs (bake Cycles), comble les texels sans source, crée les yeux, puis exporte le GLB et le .blend. |

### Le recalage en détail (`fit.py`)

1. **Normalisation.** Les deux maillages sont mis à la même échelle (pieds à 0, hauteur 1), axe Y vers le haut, face vers +Z.
2. **Repères du corps** ([landmarks.py](landmarks.py)). Le programme analyse la silhouette de face et trouve les aisselles, les épaules, les coudes, les poignets, l'entrejambe, les genoux, les chevilles, le cou, le menton et le sommet du crâne. Le même détecteur tourne sur les deux maillages, si bien que les repères se correspondent par construction.
3. **Repères du visage** ([face_landmarks.py](face_landmarks.py), [head_render.py](head_render.py)). Blender fait un rendu de la tête de face, et YuNet y trouve les yeux, le bout du nez et les coins de la bouche (score de 0,88 sur le viking). Le modèle YuNet est copié dans [yunet.onnx](yunet.onnx), empreinte SHA-256 vérifiée `8f2383e4…`.
4. **Peau extérieure seulement.** Les modèles TRELLIS sont des « doubles coques » : une peau extérieure plus une copie tournée vers l'intérieur, environ 0,2 % de la hauteur en retrait. Un remplissage de voxels depuis l'extérieur ne garde que les faces visibles du dehors. Sans ce filtre, les membres s'écrasent en filaments.
5. **Mains** (`close_fingers` dans [template.py](template.py), `hand_controls` dans `fit.py`).
   - Les doigts du maillage de base sont d'abord resserrés : c'est la pose de repos classique d'un rig.
   - La main est ensuite tournée et mise à l'échelle sur celle du personnage. L'orientation vient de la forme de la main, la longueur de la distance entre le poignet et le bout des doigts. La largeur et l'épaisseur sont mesurées par tranches (paume, doigts, bouts des doigts).
6. **Déformation grossière (TPS).** Une déformation lisse (*thin-plate spline*) déplace tous les sommets pour amener les repères du maillage de base sur ceux du personnage (191 points de contrôle).
7. **Ajustement fin (ICP non rigide).** La surface est plaquée sur la peau du personnage par étapes, d'abord raide puis de plus en plus souple. Chaque sommet reçoit un poids de confiance :
   - 0 pour les zones cachées (intérieur des orbites et de la bouche) ;
   - 0 pour le bas du visage, afin de protéger les lèvres de la moustache ;
   - 0 pour les mains, qui sont en plus maintenues en place.
8. **Bouche.** Les deux lèvres ne partagent aucune arête, donc on les remet ensemble d'un seul bloc.
9. **Yeux.** Le centre et le rayon des globes oculaires sont déduits des orbites recalées et enregistrés dans `eyes.json`.

### Résultats sur le viking

- **Écart avec la surface d'origine**, en pourcentage de la hauteur du personnage :
  - après le recalage : 0,17 % en médiane, et 95 % des sommets sont à moins de 1,42 % ;
  - après la subdivision et l'ajustement fin : 0,055 % en médiane, et 95 % des sommets sont à moins de 0,45 %.
- **Mains :** rotation de 55° ; échelle ×0,86 en longueur, ×1,64 en largeur et ×1,87 en épaisseur (mains trapues de personnage stylisé).
- **Texture :** 1,1 % des texels n'avaient aucune surface d'origine en face d'eux (intérieur des orbites et de la bouche, bout du pouce). Ils ont été comblés avec les couleurs voisines.

## 4. Ce qui marche, ce qui ne marche pas encore

**Ce qui marche :**

- **Corps :** silhouette, vêtements et ceinture fidèles. Les boucles des épaules, des coudes, des genoux et du tronc sont en place.
- **Bouche et yeux :** la bouche est fermée et les yeux sont séparés, ce qui permet de les faire cligner et regarder.
- **Texture :** aucun trou.
- **Mains :** les doigts sont joints (pose de repos classique pour un rig), avec la bonne longueur et les proportions trapues du personnage. Le pouce est devant, et chaque phalange garde ses boucles.

**Ce qui ne marche pas encore :**

1. **Mains.** Les doigts restent droits alors que ceux du viking sont légèrement pliés. Le pouce pointe vers l'avant et le bas. Côté paume, les doigts dépassent de la main d'origine, et la texture y est donc extrapolée.
2. **Visage.**
   - Le nez et le menton sont simplifiés, parce que le bas du visage n'est pas recalé afin de protéger la bouche.
   - Les ouvertures des yeux sont un peu abîmées.
   - Sous le menton apparaît une zone de couleurs incohérentes. TRELLIS peint n'importe quoi sur les zones cachées, et notre menton, plus petit, découvre celle-ci.
3. **Cheveux, moustache, tresses et accessoires.** Ils sont peints sur la surface, pas sculptés en relief, et ne bougeront pas séparément. Le fourreau disparaît.
4. **Poses et personnages.** Seul le cas d'un humanoïde debout en pose A ou T fonctionne, de face, les bras écartés du corps quand on le regarde de face. Un seul personnage a été testé.
5. **Pas de squelette** ni de poids de skinning pour l'instant.
6. **Pas d'intégration dans Studio.** Le chemin de Blender est écrit en dur dans `run.py`, et le modèle YuNet est copié dans le dossier.

## 5. Hypothèses pour régler chaque problème

Dans chaque partie, l'hypothèse en gras est celle que je recommande d'essayer en premier.

### 5.1 Mains : doigts pliés et pouce

- **H1 : ajuster la pose de la main à partir des articulations.** Le maillage de base a 4 articulations par doigt. On chercherait une dizaine d'angles (flexion de chaque doigt, ouverture et rotation du pouce) qui rapprochent au mieux la main de base de celle du personnage (distance de Chamfer sur les points de la main). Les sommets des doigts suivraient leurs phalanges, comme le fait déjà `close_fingers`. C'est robuste, car on ne touche jamais à la topologie et il y a peu de paramètres à optimiser.
- H2 : utiliser un détecteur de points de la main (MediaPipe Hands, 21 points) sur des rendus de la main sous plusieurs angles. Il n'est pas installé dans l'environnement Python, et ses performances sur des mains 3D stylisées restent à vérifier.
- H3 : si la main est un poing ou une moufle (doigts soudés), garder la pose de repos fermée, comme aujourd'hui, et transférer seulement la texture.

### 5.2 Visage : nez, menton, paupières, zone sous le menton

- **H1 : séparer la peau des poils par la couleur.** On apprend la couleur des cheveux sur le haut du crâne. Dans le bas du visage, on ne recale que sur les points dont la couleur n'est pas celle des cheveux. Le nez et le menton seraient ainsi recalés et la moustache ignorée, au lieu de figer tout le bas du visage.
- H2 : obtenir plus de repères sur le visage avec un détecteur de 68 ou 478 points (MediaPipe Face Mesh, ou « facemark LBF » d'opencv-contrib). On aurait le contour de la mâchoire, les ailes du nez, le contour des lèvres et des paupières, donc des contrôles précis pour le nez, le menton et les ouvertures des yeux.
- H3 : traiter les zones cachées. On teste la visibilité de chaque point de l'original avec des rayons venant de nombreuses directions. Pour les texels dont la source n'est jamais visible de l'extérieur (sous le menton, aux aisselles), on reprend la couleur des voisins, comme le fait `fill_misses.py`, au lieu de copier ce que TRELLIS a peint là.
- H4 : fixer l'anneau des paupières sur les coins des yeux détectés (nécessite H2).

### 5.3 Cheveux, barbe, tresses, accessoires

- **H1 : séparer le « corps » des « extras ».** Après le recalage, les parties de l'original éloignées du corps recalé (par exemple de plus de 1,5 % de la hauteur) sont des cheveux, une barbe, des tresses, des accessoires ou des vêtements amples. On les découpe en pièces séparées.
- H2 : traiter chaque pièce séparée de la même façon. On la remaille automatiquement (chaîne QuadDC et LODTailor de Studio, ou QuadriFlow dans Blender), on transfère sa texture, puis on la rattache à l'os le plus proche : la tête pour les cheveux et la barbe, le bassin pour le fourreau. C'est d'ailleurs ainsi que les personnages de jeu sont faits.
- H3 : pour les cheveux longs, les capes et les jupes, prévoir une chaîne d'os dédiée ou une simulation de tissu, plus tard.

### 5.4 Autres poses et morphologies

- **H1 : utiliser le squelette UniRig** que Studio calcule déjà, à la place de la silhouette de face. Des positions d'articulations en 3D fonctionnent quelle que soit la pose (bras devant, jambes pliées). On poserait d'abord le maillage de base sur ce squelette (skinning), puis on ferait le recalage.
- H2 : pour les personnages très stylisés (chibi, tête énorme), ajouter des repères par partie du corps.
- H3 : pour les créatures, les humanoïdes (orc, gobelin, elfe) passent par le maillage humain. Les quadrupèdes, les queues et les ailes demandent d'autres maillages de base, un par famille, avec un choix automatique du bon maillage.

### 5.5 Robustesse

- Constituer un jeu de 10 à 20 personnages variés : mince, corpulent, femme, enfant, armure, robe longue.
- Garder pour chacun les mesures de qualité comme tests de non-régression : écart médian et au 95e centile, écart des lèvres, pourcentage de texels comblés.

### 5.6 Rig automatique (prochaine grosse étape)

- Tous les personnages ont la même topologie. Un squelette et des poids de skinning préparés **une seule fois** sur le maillage de base peuvent donc resservir pour chacun : les articulations suivent le recalage, comme c'est déjà le cas pour les yeux.
- MakeHuman fournit aussi des squelettes et des poids. Ils sont probablement sous la même licence CC0, mais c'est à vérifier avant de les réutiliser. À défaut, on peut les construire une fois avec Rigify dans Blender.
- Résultat attendu : un GLB déjà riggé à l'export, avec des noms d'os compatibles Mixamo grâce à `humanoid_mapping.py`.

### 5.7 Intégration dans Studio

1. Ajouter un bouton « Topologie animable » sur un modèle généré, à côté des finitions existantes. Il lancerait les 4 étapes en tâche de fond, avec une barre de progression.
2. Déplacer les scripts dans un module de Studio. Remplacer le chemin écrit en dur par `studio_import.find_blender`, et la copie de YuNet par celui du runtime Pixal3D (`pixal3d_runtime.verified_face_detector`).
3. Livrer `makehuman_base.obj` (1,7 Mo, CC0) avec une mention de licence.
4. Ajouter des tests dans `tests/` (recalage sur un petit cas) et les faire tourner en intégration continue (`pr-checks.yml`).
5. Accélérer le bake de texture, qui tourne aujourd'hui sur le processeur : avec Cycles sur la carte graphique (CUDA ou OptiX), il serait beaucoup plus rapide.

## 6. Pour reprendre le travail

**Paramètres principaux** (tous dans `fit.py`, sauf mention contraire) :

- `schedule` : les paliers de raideur de l'ajustement fin.
- `reach` : la distance maximale de recherche, 4 % de la hauteur.
- `HAND_BANDS` : les tranches de la main utilisées pour mesurer largeur et épaisseur.
- `amount` de `close_fingers` (dans `template.py`) : à quel point les doigts sont resserrés (0,85).
- `outer_faces(voxel=1/300)` : des voxels plus fins laissent fuir le remplissage à l'intérieur de la double coque.

**Leçons apprises :**

- Les GLB de TRELLIS sont des doubles coques. Il faut toujours filtrer la peau extérieure.
- La couleur doit être bakée à travers un shader d'émission : le bake « Diffuse » rend noirs les matériaux métalliques comme la cotte de mailles.
- Dans Blender, le mode « selected to active » ne bake que l'objet actif. Il faut donc baker un œil à la fois.
- Les doigts du maillage de base pointent vers l'avant, si bien que sa silhouette de face les voit un tiers trop courts. Il faut mesurer sa main sur ses articulations.
- Pendant l'ajustement fin, une partie sans attache aux données (les mains) suit ses voisines et se déforme. Il faut la maintenir par une ancre.
- Le bake laisse en noir pur les texels qui ne trouvent aucune surface d'origine. `fill_misses.py` les repère ainsi et les comble.
