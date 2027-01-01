from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Optional, URL
from flask_ckeditor import CKEditorField

##WTForm
class CreatePostForm(FlaskForm):
    title = StringField("Blog Post Title", validators=[DataRequired(), Length(max=250)])
    subtitle = StringField("Subtitle", validators=[DataRequired(), Length(max=250)])
    img_url = StringField("Blog Image URL", validators=[DataRequired(), URL()])
    author = StringField('Author', validators=[DataRequired(), Length(max=250)])
    body = CKEditorField("Blog Content", validators=[DataRequired()])
    submit = SubmitField("Submit Post")


class GenerateArticleForm(FlaskForm):
    topic = StringField("Article Topic", validators=[DataRequired(), Length(max=180)])
    audience = SelectField(
        "Audience",
        choices=[
            ("developers", "Developers"),
            ("founders", "Founders"),
            ("beginners", "Beginners"),
            ("general", "General readers"),
        ],
        default="developers",
    )
    angle = TextAreaField(
        "Article Direction",
        validators=[Optional(), Length(max=600)],
        description="Optional notes, keywords, or points you want included.",
    )
    event_query = StringField(
        "Real Event Search",
        validators=[Optional(), Length(max=180)],
        description="Optional search phrase for current news. Defaults to the article topic.",
    )
    use_real_events = BooleanField("Use recent real-world events", default=True)
    img_url = StringField(
        "Cover Image URL",
        validators=[Optional(), URL(), Length(max=250)],
    )
    submit = SubmitField("Generate Article")


class LoginForm(FlaskForm):
    email = StringField('Email', validators=[DataRequired(), Email(), Length(max=250)])
    password = PasswordField('Password', validators=[DataRequired(), Length(max=250)])
    login = SubmitField("Log in")


class ForgotPasswordForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=250)])
    submit = SubmitField("Send Reset Link")


class ResetPasswordForm(FlaskForm):
    password = PasswordField("New Password", validators=[DataRequired(), Length(min=8, max=250)])
    confirm_password = PasswordField(
        "Confirm New Password",
        validators=[DataRequired(), EqualTo("password", message="Passwords must match.")],
    )
    submit = SubmitField("Update Password")


class LogoutForm(FlaskForm):
    submit = SubmitField("Log Out")


class InquiryForm(FlaskForm):
    name = StringField("Your name", validators=[DataRequired(), Length(max=100)])
    email = StringField("Email address", validators=[DataRequired(), Length(max=254), Email()])
    topic = SelectField("What would you like to discuss?", choices=[
        ("Product development", "Product development"),
        ("AI and automation", "AI and automation"),
        ("Partnership", "Partnership"),
        ("Other", "Other"),
    ], validators=[DataRequired()])
    message = TextAreaField("Tell us about your idea", validators=[DataRequired(), Length(max=4000)])
