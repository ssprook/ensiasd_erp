"""Support de cours + resume par Gemini API pour Odoo 20.

Circuit : le professeur depose le support -> genere le resume -> le relit/corrige
-> le valide et le publie -> l'etudiant le consulte (lecture seule).
"""
import base64
import csv
import io
import json
import re
import time
import urllib.error
import urllib.request
import zipfile
from xml.etree import ElementTree

from odoo import api, fields, models, _
from odoo.exceptions import UserError

TEXT_FORMATS = {'.txt', '.md', '.rst', '.html', '.htm', '.xml'}
OFFICE_FORMATS = {'.docx', '.pptx', '.odt', '.xlsx'}
IMAGE_FORMATS = {'.png', '.jpg', '.jpeg', '.webp', '.gif'}

MAX_SOURCE_CHARS = 60000   # au-dela, le texte est tronque (signale dans le formulaire)
CHUNK_SIZE = 6000          # taille d'un bloc (~1 800 tokens) : laisse de la place a la reponse dans le contexte
MAX_NEW_TOKENS = 900       # plafond de longueur d'une reponse
GEMINI_TIMEOUT = 900       # secondes
GEMINI_API_BASE = 'https://generativelanguage.googleapis.com/v1beta/models'

SYSTEM_PROMPT = (
    "Vous etes un assistant pedagogique. Repondez UNIQUEMENT en francais. "
    "Redigez un resume fidele, structure et concis du cours fourni. "
    "Conservez les definitions, formules, etapes et avertissements importants. N inventez rien. "
    "Format : texte brut sans Markdown (pas de **, pas de #), titres en MAJUSCULES, "
    "puces avec \"- \", une idee par ligne. "
    "Pas d'introduction, pas de conclusion, aucun commentaire sur votre propre travail."
)
CHUNK_PROMPT = ("Resumez en francais l'extrait de cours suivant en 8 a 12 puces maximum, "
                "sans introduction ni commentaire :\n\n%s")
MERGE_PROMPT = (
    "Voici des resumes partiels d'un meme cours. Fusionnez-les en UN SEUL resume final, en francais, "
    "sans repetition, sans introduction, sans commentaire et sans liste de modifications. "
    "Maximum 20 puces. Gardez le format : titres en MAJUSCULES, puces avec \"- \", une idee par ligne.\n\n%s"
)


class CourseMaterial(models.Model):
    _name = 'ensiasd.course.material'
    _description = 'Support et resume de cours'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='Titre du support', required=True, tracking=True)
    module_code = fields.Char(string='Module', required=True, tracking=True,
                              help="Code ou intitule du module (ex. Base de Donnees, Reseaux).")
    teacher_id = fields.Many2one('res.users', string='Professeur', default=lambda self: self.env.user,
                                 tracking=True)
    attachment = fields.Binary(required=True, attachment=True)
    attachment_name = fields.Char(required=True)
    source_format = fields.Char(compute='_compute_source_format')

    # Pas de tracking sur le resume : le chatter l'afficherait sur une seule ligne, sans retours a la ligne.
    summary = fields.Text(string='Resume')
    summary_state = fields.Selection(
        [('draft', 'Brouillon'), ('generated', 'Genere'), ('published', 'Publie'), ('error', 'Erreur')],
        string='Statut', default='draft', readonly=True, tracking=True, copy=False)
    summary_error = fields.Text(readonly=True, copy=False)
    generated_date = fields.Datetime(string='Genere le', readonly=True, copy=False)
    ai_model = fields.Char(string='Modele IA utilise', readonly=True, copy=False)
    generation_seconds = fields.Float(string='Duree de generation (s)', readonly=True, copy=False)
    source_truncated = fields.Boolean(string='Texte source tronque', readonly=True, copy=False,
                                      help="Le support depasse %d caracteres : seul le debut a ete resume." % MAX_SOURCE_CHARS)
    validated_by = fields.Many2one('res.users', string='Valide par', readonly=True, copy=False)
    validated_date = fields.Datetime(string='Valide le', readonly=True, copy=False)

    # ------------------------------------------------------------------ fichier
    @api.depends('attachment_name')
    def _compute_source_format(self):
        for record in self:
            record.source_format = record._suffix(record.attachment_name).upper().lstrip('.')

    @staticmethod
    def _suffix(filename):
        return '.' + filename.rsplit('.', 1)[-1].lower() if filename and '.' in filename else ''

    def _attachment_filename(self):
        """Nom du fichier, meme si Odoo n'a pas rempli filename=."""
        self.ensure_one()
        if self.attachment_name:
            return self.attachment_name
        attachment = self._linked_attachment()
        return attachment.name or self.name or ''

    def _linked_attachment(self):
        self.ensure_one()
        return self.env['ir.attachment'].sudo().search([
            ('res_model', '=', self._name),
            ('res_id', '=', self.id),
            ('res_field', '=', 'attachment'),
        ], order='id desc', limit=1)

    def _attachment_payload(self):
        """Octets d'origine du fichier (jamais la valeur abregee affichee dans un formulaire)."""
        self.ensure_one()
        attachment = self._linked_attachment()
        if attachment and attachment.raw:
            raw = attachment.raw
            return raw.encode('utf-8') if isinstance(raw, str) else raw
        encoded = self.with_context(bin_size=False).attachment or b''
        return base64.b64decode(encoded)

    # --------------------------------------------------------------- extraction
    @staticmethod
    def _xml_text(content):
        root = ElementTree.fromstring(content)
        return ' '.join(node.text.strip() for node in root.iter() if node.text and node.text.strip())

    @api.model
    def _extract_office_text(self, payload, suffix):
        try:
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                names = archive.namelist()
                if suffix == '.docx':
                    targets = ['word/document.xml']
                elif suffix == '.pptx':
                    targets = sorted(n for n in names if n.startswith('ppt/slides/slide') and n.endswith('.xml'))
                elif suffix == '.xlsx':
                    targets = [n for n in names if n == 'xl/sharedStrings.xml' or n.startswith('xl/worksheets/sheet')]
                else:
                    targets = ['content.xml']
                return ' '.join(self._xml_text(archive.read(n)) for n in targets if n in names)
        except (zipfile.BadZipFile, ElementTree.ParseError, KeyError):
            return ''

    @api.model
    def _extract_text(self, payload, filename):
        suffix = self._suffix(filename)
        if suffix in TEXT_FORMATS:
            return payload.decode('utf-8', errors='replace')
        if suffix == '.csv':
            return ' '.join(' | '.join(row) for row in csv.reader(io.StringIO(payload.decode('utf-8', errors='replace'))))
        if suffix in OFFICE_FORMATS:
            return self._extract_office_text(payload, suffix)
        if suffix == '.pdf':
            try:
                from pypdf import PdfReader
            except ImportError:
                raise UserError(_("Le paquet Python 'pypdf' est requis pour les PDF (pip install pypdf)."))
            try:
                return ' '.join(page.extract_text() or '' for page in PdfReader(io.BytesIO(payload), strict=False).pages)
            except Exception as error:
                raise UserError(_("Impossible de lire le PDF '%s' avec pypdf: %s") % (filename, error))
        return ''

    # ----------------------------------------------------------------------- IA
    @api.model
    def _ai_model_name(self):
        params = self.env['ir.config_parameter'].sudo()
        return params.get_str('ensiasd_course_summary.gemini_model') or 'gemini-3.8-flash'

    @api.model
    def _gemini_api_key(self):
        params = self.env['ir.config_parameter'].sudo()
        return params.get_str('ensiasd_course_summary.gemini_api_key')

    @api.model
    def _call_ai(self, contents):
        model = self._ai_model_name()
        api_key = self._gemini_api_key()
        if not api_key:
            raise UserError(_("La cle API Gemini n'est pas configuree. Ouvrez Resume IA > Configuration."))

        parts = []
        for item in contents:
            if item.get('type') == 'input_text':
                parts.append({'text': item.get('text', '')})
            elif item.get('type') == 'input_image' and item.get('image_url'):
                data_url = item['image_url']
                header, encoded = data_url.split(',', 1)
                mime_type = header.split(';', 1)[0].split(':', 1)[-1]
                parts.append({'inline_data': {'mime_type': mime_type, 'data': encoded}})

        endpoint = '%s/%s:generateContent' % (GEMINI_API_BASE, model)
        body = json.dumps({
            'systemInstruction': {'parts': [{'text': SYSTEM_PROMPT}]},
            'contents': [{'role': 'user', 'parts': parts}],
            'generationConfig': {'temperature': 0.2, 'maxOutputTokens': MAX_NEW_TOKENS},
        }).encode('utf-8')
        request = urllib.request.Request(endpoint, data=body, method='POST',
                                         headers={'Content-Type': 'application/json', 'x-goog-api-key': api_key})
        try:
            with urllib.request.urlopen(request, timeout=GEMINI_TIMEOUT) as response:
                result = json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as error:
            raise UserError(_("Gemini a refuse la demande (%s): %s") % (
                error.code, error.read().decode('utf-8', errors='replace')[:500]))
        except urllib.error.URLError as error:
            raise UserError(_("L'API Gemini est inaccessible : %s") % error.reason)
        except (TimeoutError, OSError):
            raise UserError(_("Gemini n'a pas repondu dans le delai de %s secondes.") % GEMINI_TIMEOUT)
        except ValueError:
            raise UserError(_("Reponse de Gemini illisible (JSON invalide)."))
        candidates = result.get('candidates') or []
        answer = '\n'.join(
            part.get('text', '') for part in (candidates[0].get('content') or {}).get('parts', [])
            if part.get('text')
        ).strip() if candidates else ''
        if not answer:
            details = (result.get('promptFeedback') or {}).get('blockReason')
            if details:
                raise UserError(_("Gemini a bloque la demande (%s).") % details)
            raise UserError(_("Gemini n'a retourne aucun texte exploitable."))
        return self._clean_summary(answer)

    @staticmethod
    def _clean_summary(text):
        """Le champ Texte d'Odoo n'interprete pas le Markdown : on retire ** et #, on met des puces « - »."""
        text = text.replace('\r\n', '\n')
        text = re.sub(r'\*\*|__', '', text)
        text = re.sub(r'(?m)^[ \t]*#{1,6}[ \t]*', '', text)
        text = re.sub(r'(?m)^([ \t]*)[*•][ \t]+', r'\1- ', text)
        text = re.sub(r'\n{3,}', '\n\n', text)
        return text.strip()

    @api.model
    def _summarise_text(self, text):
        """Resume par blocs puis fusion. Retourne (resume, texte_tronque)."""
        truncated = len(text) > MAX_SOURCE_CHARS
        text = text[:MAX_SOURCE_CHARS]
        chunks = [text[i:i + CHUNK_SIZE] for i in range(0, len(text), CHUNK_SIZE)]
        partials = [self._call_ai([{'type': 'input_text', 'text': CHUNK_PROMPT % chunk}]) for chunk in chunks]
        if len(partials) == 1:
            return partials[0], truncated
        merged = self._call_ai([{'type': 'input_text', 'text': MERGE_PROMPT % '\n\n'.join(partials)}])
        return merged, truncated

    # ------------------------------------------------------------------ actions
    @staticmethod
    def _notification(message, kind):
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': _('Resume IA'), 'message': message, 'type': kind, 'sticky': kind == 'danger'},
        }

    def action_generate_summary(self):
        """Genere le resume. Une erreur est ENREGISTREE (statut Erreur) et affichee
        dans une notification, sans lever d'exception : lever une exception annulerait
        la transaction et le statut Erreur serait perdu."""
        errors = []
        for record in self:
            if record.summary_state == 'published':
                errors.append(_("'%s' est publie : retirez-le de la publication avant de regenerer.") % record.name)
                continue
            started = time.monotonic()
            try:
                payload = record._attachment_payload()
                filename = record._attachment_filename()
                suffix = record._suffix(filename)
                truncated = False
                if suffix in IMAGE_FORMATS:
                    media = 'image/jpeg' if suffix in {'.jpg', '.jpeg'} else 'image/%s' % suffix.lstrip('.')
                    data_url = 'data:%s;base64,%s' % (media, base64.b64encode(payload).decode('ascii'))
                    summary = record._call_ai([
                        {'type': 'input_image', 'image_url': data_url},
                        {'type': 'input_text', 'text': 'Resume le contenu pedagogique de cette image.'}])
                else:
                    text = record._extract_text(payload, filename).replace('\x00', ' ').strip()
                    if not text:
                        raise UserError(_(
                            "Contenu non lisible pour '%s'. Les PDF scannes doivent passer par un OCR. "
                            "Formats acceptes : PDF texte, DOCX, PPTX, ODT, XLSX, CSV, TXT, Markdown, HTML, XML et images."
                        ) % (filename or 'fichier sans nom'))
                    # On garde les retours a la ligne (structure du cours) ; on ne compacte que les espaces.
                    text = re.sub(r'[ \t\r\f\v]+', ' ', text)
                    text = re.sub(r'\n\s*\n+', '\n\n', text)
                    summary, truncated = record._summarise_text(text)
                record.write({
                    'summary': summary,
                    'summary_state': 'generated',
                    'summary_error': False,
                    'source_truncated': truncated,
                    'generated_date': fields.Datetime.now(),
                    'ai_model': record._ai_model_name(),
                    'generation_seconds': round(time.monotonic() - started, 1),
                    'validated_by': False,
                    'validated_date': False,
                })
            except UserError as error:
                message = str(error)
                record.write({'summary_state': 'error', 'summary_error': message})
                errors.append('%s : %s' % (record.name, message))
        if errors:
            return self._notification('\n'.join(errors), 'danger')
        return self._notification(_("Resume genere. Relisez-le puis cliquez sur « Valider et publier »."), 'success')

    def action_publish(self):
        """Le professeur relit le resume puis le rend visible aux etudiants."""
        for record in self:
            if not (record.summary or '').strip():
                raise UserError(_("Aucun resume a publier pour '%s'.") % record.name)
            record.write({
                'summary_state': 'published',
                'validated_by': self.env.user.id,
                'validated_date': fields.Datetime.now(),
            })
        return True

    def action_unpublish(self):
        for record in self:
            record.write({'summary_state': 'generated', 'validated_by': False, 'validated_date': False})
        return True
