from django import forms
from django.contrib.auth.models import Group, User

from reports.models import YEARS, KPITarget, ReportNote, SavedFilter
from reports.roles import ROLES


class UserForm(forms.ModelForm):
    """Add or edit a user: one role (or none) plus any departments."""

    role = forms.ChoiceField(required=False, choices=[("", "No role (departments only)")] + [(r, r) for r in ROLES])
    departments = forms.ModelMultipleChoiceField(queryset=Group.objects.none(), required=False,
                                                 widget=forms.CheckboxSelectMultiple)
    password = forms.CharField(required=False, strip=False, widget=forms.PasswordInput(render_value=False),
                               help_text="At least 8 characters. Leave blank to keep the current password.")

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "is_active"]
        labels = {"is_active": "Active (can sign in)"}

    def __init__(self, *args, allow_admin=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not allow_admin:
            self.fields["role"].choices = [c for c in self.fields["role"].choices if c[0] != "Administrator"]
        self.fields["departments"].queryset = Group.objects.exclude(name__in=ROLES).order_by("name")
        if self.instance.pk:
            groups = self.instance.groups.all()
            self.initial["role"] = next((g.name for g in groups if g.name in ROLES), "")
            self.initial["departments"] = [g for g in groups if g.name not in ROLES]
        else:
            self.fields["password"].required = True
            self.fields["password"].help_text = "At least 8 characters."

    def clean_password(self):
        password = self.cleaned_data["password"]
        if password and len(password) < 8:
            raise forms.ValidationError("Use at least 8 characters.")
        return password

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data["password"]:
            user.set_password(self.cleaned_data["password"])
        user.save()
        groups = list(self.cleaned_data["departments"])
        if self.cleaned_data["role"]:
            groups.append(Group.objects.get_or_create(name=self.cleaned_data["role"])[0])
        user.groups.set(groups)
        return user


class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Group
        fields = ["name"]
        labels = {"name": "Department name"}

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if name in ROLES:
            raise forms.ValidationError("That is a role name. Pick another name for the department.")
        return name


class KPITargetForm(forms.ModelForm):
    class Meta:
        model = KPITarget
        fields = ["metric", "year", "target"]
        labels = {"metric": "Figure", "year": "Year", "target": "Target"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["metric"].choices = [("", "Choose a figure")] + KPITarget.METRICS
        self.fields["year"].choices = [("", "All years")] + [(y, str(y)) for y in YEARS]

    def clean_target(self):
        target = self.cleaned_data["target"]
        if target <= 0:
            raise forms.ValidationError("The target must be more than 0.")
        return target


class NoteForm(forms.ModelForm):
    class Meta:
        model = ReportNote
        fields = ["text"]
        labels = {"text": "Note"}
        widgets = {"text": forms.Textarea(attrs={"rows": 3, "maxlength": 1000,
                                                 "placeholder": "What did you notice in this report?"})}


class SavedFilterForm(forms.ModelForm):
    class Meta:
        model = SavedFilter
        fields = ["name"]
        labels = {"name": "Name this view"}
