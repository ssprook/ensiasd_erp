from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    ensiasd_gemini_model = fields.Char(
        string='Modele Gemini', default='gemini-3.8-flash',
        config_parameter='ensiasd_course_summary.gemini_model')
    ensiasd_gemini_api_key = fields.Char(
        string='Cle API Gemini', password=True,
        config_parameter='ensiasd_course_summary.gemini_api_key')
