# Personnages et animations dans TRELLIS Studio

Guide local Desktop · Mise à jour du 13 décembre 2026

[Préparation V5](V5.md) · [Mira en mouvement](out_mira/Mira.mp4) · [Gestes du Viking](out_viking_v5/gestes_clignement/Viking.mp4) · [Clignement en gros plan](out_viking_v5/gestes_clignement/Clignement.mp4)

## Préparer un personnage

1. Ouvrir un humanoïde statique terminé, debout, de face, en pose A ou T. Les mains doivent être dégagées et les doigts séparés. Le modèle doit contenir un seul objet maillé.
2. Dans **Prepare → Animatable topology**, conserver **Keep original mesh and textures** pour retrouver la silhouette, le visage et les textures de la source. Cette option exige une seule surface triangulaire indexée avec données intégrées. La décocher pour reconstruire une topologie avec des yeux indépendants.
3. **Separate visible clothing, hair and accessories** sépare les régions détectées. Masquer un vêtement peut révéler une ouverture. Les deux options sont cochées à la première ouverture.
4. Cliquer sur **Create rigged copy**. Ouvrir la nouvelle copie dans **Animate → Humanoids**. Sélectionner une animation standard et sa durée, puis **Add to model**. Vérifier les mains dans **Added**.
5. Pour ajuster les pivots d’un squelette compatible, utiliser **Animate → Edit rig → Deformation check**. Comparer **Original** et **Adjusted**, puis **Save rig copy**. Exporter par **Export → Blender** pour récupérer la scène et le GLB. Les fichiers avec plusieurs groupes de liaison au squelette, dont les démos avec paupières ajoutées, peuvent être refusés par **Edit rig**. Partir de la copie articulée de base.

**Add rig → Advanced → Articulated fingers** appartient au parcours UniRig sur un modèle sans squelette. La copie V5 possède déjà 54 os. Le [guide V5](V5.md) détaille les options en ligne de commande et les limites des deux types de maillages.

## Corriger un ancien clip dont les doigts s’écrasent

Les nouvelles animations standard utilisent le transfert corrigé. Les clips enregistrés conservent leurs anciennes rotations. Pour recalculer une animation standard existante, choisir sa carte dans la bibliothèque, modifier temporairement la durée et cliquer sur **Update**. Attendre la fin, rétablir la durée souhaitée et refaire **Update**. Répéter uniquement pour les clips concernés. Pour conserver une ancienne version personnalisée, l’exporter avant la mise à jour.

Le transfert précédent pouvait confondre deux doigts orientés différemment et cumuler une correction du poignet avec la rotation des phalanges. Sur le Viking, la première phalange de l’index gauche tournait de 157° au début de la marche. Elle tourne désormais de 15°.

- [retarget_motions.py](../retarget_motions.py) associe les cinq doigts par leur nom lorsque les deux squelettes les identifient. Il mesure chaque rotation relativement au parent, puis la projette sur les axes de flexion et d’écartement de la main cible. La flexion est limitée davantage au repos, en marche et en course. Les mains dont les noms ne sont pas reconnus conservent la correspondance géométrique.
- [standard_animations.py](../standard_animations.py) privilégie la chaîne Neck → Head lorsqu’elle est identifiée, pour éviter de choisir un œil comme sommet du squelette.

### Mesures sur les exports Studio

Le tableau indique le nombre moyen d’arêtes des deux mains dont la longueur passe sous la moitié de leur longueur au repos. Chaque clip de trois secondes est évalué sur 73 instants, bornes comprises, après réimport dans Blender. Les images montrent la main gauche avant et après correction.

| Personnage et mouvement | Avant | Après |
|---|---:|---:|
| [Viking, marche](correction_mains/Viking/mains.png) | 698,2 | 0 |
| Mira, repos | 1 237 | 0 |
| Mira, course | 1 238 | 0 |
| [Mira, marche](correction_mains/Mira/mains.png) | 1 238,3 | 0 |
| Mira, prise sur une table | 1 081,4 | 3,8 |

Le maximum résiduel pour la prise est de quatre arêtes. Ces mesures ne vérifient ni les collisions entre doigts ni le contact avec tous les objets.

| Copies corrigées | GLB | Blender |
|---|---|---|
| Viking, un clip | [Modèle](correction_mains/Viking/model.glb) | [Scène](correction_mains/Viking/model.blend) |
| Mira, quatre clips | [Modèle](correction_mains/Mira/model.glb) | [Scène](correction_mains/Mira/model.blend) |

## Démonstrations et limites

Les deux démonstrations utilisent des paupières supplémentaires ajustées à leur visage. Ces réglages et la prise de balle sont propres aux scènes de démonstration. La préparation standard ne les ajoute pas automatiquement.

- **Mira** — [image originale](Mira.png), [surface après projection du visage](mira_generation/Mira_face.glb), [copie articulée](out_mira/character_source_skin.glb), [animation de sept secondes](out_mira/Mira.glb), [archive complète](out_mira/Mira_complet.zip). Ce test local a utilisé TRELLIS.2 à 512 et conserve 190 290 triangles de base. La Mira de l’utilisateur dans le tableau provient d’une autre génération Studio.
- **Viking** — [copie fidèle](out_viking_v5/character_source_skin.glb), [lancer](out_viking_v5/gestes_clignement/lancer.mp4), [bras tendu](out_viking_v5/gestes_clignement/bras_tendu.mp4), [salut](out_viking_v5/gestes_clignement/au_revoir.mp4), [archive avec clignement](out_viking_v5/gestes_clignement/Viking_clignement.zip). Les yeux blancs sont présents sur la référence.

## Contrôles intégrés à Studio

Lors de la génération, [pose_quality.py](pose_quality.py) vérifie les poids, les coutures et le retour au repos. En mode fidèle, [check_source_skin.py](check_source_skin.py) vérifie la géométrie après réimport et enregistre la scène Blender. Les chiffres ci-dessus résument la campagne précédente. Les scripts et rapports de cette campagne ont été retirés.

## Historique

[V4 et prise de poignée](V4.md) · [V3 et pièces séparées](V3.md) · [V2 et audit](V2.md) · [Note initiale](README_initial.md). Les limites et les commandes de ces documents décrivent leur version respective.
