# ENSIASD — Résumé de cours par IA

Module personnalisé pour **Odoo 20**. Il permet de déposer des supports de cours, de générer un résumé avec l’API **Gemini**, puis de le relire et de le publier depuis Odoo.

Le module couvre les supports et leurs résumés. Il ne gère pas les inscriptions, les notes, les emplois du temps ou les dossiers des étudiants.

## Parcours d’utilisation

1. Dans **Résumé IA > Supports de cours**, créez un support avec son titre, son module et son fichier.
2. Cliquez sur **Générer le résumé IA**. Le résumé est enregistré avec le statut *Généré*.
3. Relisez et corrigez le texte dans l’onglet **Résumé IA**.
4. Cliquez sur **Valider et publier** lorsque le résumé est prêt.
5. Pour retirer un résumé publié, utilisez **Retirer de la publication**. Le résumé repasse au statut *Généré*.

La génération seule ne rend pas le résumé publié. La relecture et la publication sont des actions distinctes.

## Rôles et accès

Le module définit trois groupes ENSIASD, à attribuer aux utilisateurs depuis leur fiche utilisateur :

| Groupe | Accès prévu |
| --- | --- |
| Étudiant | Lire les supports |
| Professeur | Créer, lire et modifier les supports ; générer, valider et publier les résumés |
| Responsable scolarité | Accès complet, y compris la suppression ; inclut le rôle professeur |

Les droits sont déclarés dans `security/`. Vérifiez leur configuration sur votre base Odoo avant une mise en production. En particulier, la restriction de lecture des étudiants aux seuls supports publiés nécessite une règle d’enregistrement Odoo ; elle n’est pas définie dans les fichiers actuels du module.

## Installation

### Prérequis

- Odoo 20
- Une clé API Gemini créée dans Google AI Studio
- Un modèle Gemini accessible avec cette clé, par exemple `gemini-3.8-flash`
- Un accès réseau depuis le serveur Odoo vers `generativelanguage.googleapis.com`
- Le paquet Python `pypdf` dans l’environnement Python utilisé par Odoo, pour la lecture des PDF

### Étapes

1. Copiez le dossier `ensiasd_course_summary` dans un répertoire d’extensions Odoo (`addons`).
2. Installez la dépendance PDF :

   ```bash
   pip install pypdf
   ```

3. Redémarrez Odoo, actualisez la liste des applications et installez **ENSIASD - Resume de cours par IA**.
4. Ouvrez **Résumé IA > Configuration**, saisissez votre clé API Gemini et vérifiez le modèle choisi. La valeur par défaut est `gemini-3.8-flash`.

La clé est enregistrée dans les paramètres système Odoo. Limitez l’accès au menu de configuration et ne partagez pas cette clé dans le dépôt ou les journaux.

## Formats pris en charge

Le module sait extraire du texte depuis :

- PDF contenant du texte (avec `pypdf`)
- DOCX, PPTX, ODT et XLSX
- CSV, TXT, Markdown, RST, HTML et XML
- Images PNG, JPG/JPEG, WebP et GIF, transmises à Gemini comme images

Les PDF numérisés ne fournissent généralement pas de texte extractible : un outil OCR est nécessaire pour les traiter comme du texte. Les documents sans contenu extractible sont signalés comme non lisibles.

## Génération des résumés

Pour les documents textuels, le module extrait le contenu, le limite à **60 000 caractères**, le découpe en blocs de **6 000 caractères**, résume les blocs avec Gemini, puis fusionne les résumés partiels. Le formulaire indique si le texte source a été tronqué. Pour les images, le contenu est envoyé directement au modèle.

Le modèle, la date et la durée de génération sont enregistrés avec le support. Le texte est demandé en français et sous forme de résumé structuré. Un résumé produit par IA peut contenir des erreurs : le professeur doit le vérifier avant publication.

## Dépannage

- **Clé API manquante ou refusée** : vérifiez la valeur enregistrée et l’accès du projet Google à l’API Gemini.
- **Modèle introuvable ou non disponible** : vérifiez le nom du modèle choisi et son accès avec votre clé.
- **Erreur lors de la lecture d’un PDF** : vérifiez que `pypdf` est installé dans le bon environnement Python.
- **Support sans texte** : vérifiez le fichier. Pour un PDF scanné, passez par un OCR avant de le déposer.
- **Génération longue** : le traitement est synchrone et dépend du matériel, de la taille du support, de la connexion réseau et du modèle. Un délai serveur Odoo peut être atteint sur un cours volumineux.
