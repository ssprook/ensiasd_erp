# ENSIASD ERP

Ce dépôt contient un module personnalisé pour **Odoo 20** destiné à gérer des supports de cours et à préparer des résumés avec l’API **Gemini** de Google.

Le module ne constitue pas un ERP complet de scolarité : il ajoute à Odoo un espace de dépôt, de résumé et de publication de supports pédagogiques.

## Fonctionnement

1. Un professeur crée un support, indique son titre et son module, puis joint un fichier.
2. Il lance la génération du résumé. Le module extrait le texte du document ou transmet une image à Gemini.
3. Le professeur relit et peut corriger le résumé proposé.
4. Il valide et publie le résumé pour le rendre consultable dans Odoo.

La génération ne publie pas automatiquement le résultat. Le professeur garde la main sur la validation.

## Contenu du dépôt

```text
ensiasd_course_summary/
├── models/       # Modèle des supports et paramètres Gemini
├── security/     # Groupes et droits d’accès
├── views/        # Écrans, menus et configuration
├── __manifest__.py
└── README.md     # Documentation détaillée du module
```

## Prérequis

- Odoo 20
- Python utilisé par l’installation d’Odoo
- Le paquet Python `pypdf` pour lire les PDF
- Une clé API Gemini créée dans Google AI Studio
- Un modèle Gemini disponible pour votre clé, par exemple `gemini-3.8-flash`
- Un accès réseau depuis le serveur Odoo vers l’API Gemini

## Installation rapide

1. Copiez le dossier `ensiasd_course_summary` dans un répertoire d’extensions Odoo (`addons`).
2. Installez la dépendance PDF dans l’environnement Python d’Odoo :

   ```bash
   pip install pypdf
   ```

3. Redémarrez Odoo, actualisez la liste des applications et installez **ENSIASD - Resume de cours par IA**.
4. Dans le menu **Resume IA > Configuration**, indiquez la clé API Gemini et le modèle à utiliser.

Consultez [le README du module](ensiasd_erp/README.md) pour les formats pris en charge et les détails de configuration.

## Traitement des documents

Les documents textuels et les images sont transmis au service Gemini configuré pour produire un résumé. La clé API doit rester confidentielle. La qualité du résultat dépend du document et du modèle choisi.

Les PDF numérisés nécessitent de l’OCR pour obtenir leur texte, et les schémas ou formules peuvent être mal interprétés. Le résumé doit être relu avant publication.
