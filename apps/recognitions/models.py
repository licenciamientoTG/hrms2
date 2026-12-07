import unicodedata
import re
import os

from django.db import models
from django.core.validators import RegexValidator
from django.utils.translation import gettext_lazy as _
from django.conf import settings
from django.contrib.auth.models import Group


def _sanitize_upload(subdir, instance, filename):
    """Reemplaza caracteres no-ASCII del nombre de archivo antes de guardarlo."""
    name, ext = os.path.splitext(filename)
    # Normaliza unicode (ej. á → a, ñ → n) y elimina lo que queda no-ASCII
    name = unicodedata.normalize('NFKD', name)
    name = name.encode('ascii', 'ignore').decode('ascii')
    name = re.sub(r'[^\w\s.-]', '', name).strip().replace(' ', '_')
    name = name or 'archivo'
    return f"{subdir}/{name}{ext}"


def recognition_image_upload(instance, filename):
    return _sanitize_upload('recognitions', instance, filename)


def recognition_media_upload(instance, filename):
    return _sanitize_upload('recognitions', instance, filename)


def recognition_cover_upload(instance, filename):
    return _sanitize_upload('recognitions/covers', instance, filename)

HEX_VALIDATOR = RegexValidator(
    regex=r"^#[0-9A-Fa-f]{6}$",
    message=_("Usa un color válido en formato #RRGGBB"),
)

class RecognitionCategory(models.Model):
    title = models.CharField(_("Título"), max_length=100, unique=True)
    points = models.PositiveIntegerField(_("Puntos"), default=0)

    # Color libre (el usuario lo elige)
    color_hex = models.CharField(
        _("Color"), max_length=7, validators=[HEX_VALIDATOR], default="#1E3361"
    )

    # Imagen de portada opcional
    cover_image = models.ImageField(
        _("Imagen de portada"), upload_to=recognition_cover_upload, null=True, blank=True
    )

    # Switches para la portada
    confetti_enabled = models.BooleanField(_("Efecto confeti"), default=True)
    show_points = models.BooleanField(_("Mostrar puntaje"), default=False)

    # Organización
    is_active = models.BooleanField(_("Activo"), default=True)
    order = models.PositiveIntegerField(_("Orden"), default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "title"]

    def __str__(self):
        return self.title

User = settings.AUTH_USER_MODEL

class Recognition(models.Model):
    author      = models.ForeignKey(User, on_delete=models.CASCADE, related_name='recognitions_sent')
    category    = models.ForeignKey('RecognitionCategory', on_delete=models.PROTECT)
    message     = models.TextField(blank=True)
    image       = models.ImageField(upload_to=recognition_image_upload, blank=True, null=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    email_subject = models.CharField(max_length=255, blank=True, null=True)
    target_groups = models.ManyToManyField(Group, blank=True, related_name='visible_recognitions')
    is_public = models.BooleanField(default=False)
    is_priority = models.BooleanField(default=False)
    priority_viewed_by = models.ManyToManyField(User, blank=True, related_name='viewed_priority_recognitions')

    recipients  = models.ManyToManyField(User, related_name='recognitions_received', through='RecognitionRecipient')

    likes = models.ManyToManyField(
        User, through='RecognitionLike',
        related_name='recognitions_liked', blank=True
    )

    # === NUEVO: programación / publicación / notificaciones ===
    publish_at   = models.DateTimeField(null=True, blank=True, help_text="Cuándo debe publicarse (hora local).")
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    notify_email = models.BooleanField(default=True)
    notify_push  = models.BooleanField(default=True)
    emailed_at   = models.DateTimeField(null=True, blank=True)
    email_channels = models.JSONField(null=True, blank=True)  # p.ej. ["corpo","juarez"]

    STATUS_CHOICES = (
        ("draft", "Borrador"),
        ("scheduled", "Programado"),
        ("published", "Publicado"),
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="draft", db_index=True)

    # Cumpleaños creados por la sincronización de Drive: número de reloj y
    # nombre con los que se matcheó al empleado al crear el comunicado. Se
    # vuelve a buscar con estos datos al momento de publicar (en vez de
    # confiar en 'recipients', que se vacía si el empleado se da de baja).
    cumpleanos_numero_empleado = models.CharField(max_length=20, null=True, blank=True)
    cumpleanos_nombre = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        ordering = ("-published_at", "-created_at")
        
        permissions = [
            ("Modulo_comunicados", "Acceso al Módulo de Comunicados"),
        ]

    def __str__(self):
        return f'{self.author} → {self.category} ({self.created_at:%Y-%m-%d})'

    @property
    def is_published(self) -> bool:
        return bool(self.published_at)

class RecognitionLike(models.Model):
    REACTION_CHOICES = [
        ('like',  '👍'),
        ('love',  '❤️'),
        ('haha',  '😂'),
        ('wow',   '😮'),
        ('sad',   '😢'),
        ('angry', '😡'),
    ]
    recognition   = models.ForeignKey(Recognition, on_delete=models.CASCADE, related_name='likes_rel')
    user          = models.ForeignKey(User, on_delete=models.CASCADE)
    reaction_type = models.CharField(max_length=10, choices=REACTION_CHOICES, default='like')
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = (('recognition', 'user'),)  # un usuario, una reacción por comunicado

class RecognitionRecipient(models.Model):
    recognition = models.ForeignKey(Recognition, on_delete=models.CASCADE)
    user        = models.ForeignKey(User, on_delete=models.CASCADE)

class RecognitionComment(models.Model):
    recognition = models.ForeignKey(
        'Recognition',
        on_delete=models.CASCADE,
        related_name='comments'
    )
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    body = models.TextField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'Comment by {self.author} on {self.recognition_id}'

class RecognitionMedia(models.Model):
    recognition = models.ForeignKey(
        Recognition,
        on_delete=models.CASCADE,
        related_name='media'
    )
    file = models.ImageField(upload_to=recognition_media_upload)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'Media #{self.pk} of Rec #{self.recognition_id}'


class RecognitionLink(models.Model):
    recognition = models.ForeignKey(
        Recognition,
        on_delete=models.CASCADE,
        related_name='links'
    )
    label = models.CharField(max_length=200)
    url   = models.URLField(max_length=2000)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return f'{self.label} → {self.url[:60]}'
