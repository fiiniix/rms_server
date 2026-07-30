from rest_framework import serializers
from authentications.models import *
from django.contrib.auth import authenticate
from rest_framework.exceptions import AuthenticationFailed


# ================================
# USER SERIALIZERS (For main User model)
# ================================

class UserSerializer(serializers.ModelSerializer):
    """Serializer for User model (Fiiniix staff and external users)"""
    
    full_name = serializers.SerializerMethodField()
    user_type_display = serializers.SerializerMethodField()
    
    class Meta:
        model = User
        fields = [
            'id', 'username', 'email', 'first_name', 'last_name', 'middle_name',
            'full_name', 'phone_number', 'staff_id_number', 'country', 'postcode',
            'is_active', 'is_staff', 'is_fiiniix_employee', 'user_type_display',
            'department', 'position', 'regional_office', 'area_office', 
            'service_centre', 'staff_level', 'staff_position', 'profile_pic',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at', 'is_active', 'is_staff']
        extra_kwargs = {'password': {'write_only': True}}

    def get_full_name(self, obj):
        """Get user's full name"""
        return obj.get_full_name()
    
    def get_user_type_display(self, obj):
        """Get user type as display string"""
        user_types = {
            'fiiniix_employee': 'Fiiniix Employee',
            'company_admin': 'Company Admin',
            'company_staff': 'Company Staff',
            'external_user': 'External User'
        }
        return user_types.get(obj.user_type, 'Unknown')

    def create(self, validated_data):
        """Create a new user"""
        password = validated_data.pop('password', None)
        user = User(**validated_data)
        
        if password:
            user.set_password(password)
        
        user.save()
        return user

    def update(self, instance, validated_data):
        """Update an existing user"""
        password = validated_data.pop('password', None)
        
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        
        if password:
            instance.set_password(password)
        
        instance.save()
        return instance


class UserCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating new users"""
    password = serializers.CharField(write_only=True, required=True, min_length=8)
    password_confirm = serializers.CharField(write_only=True, required=True, min_length=8)
    
    class Meta:
        model = User
        fields = [
            'username', 'email', 'first_name', 'last_name', 'middle_name',
            'phone_number', 'staff_id_number', 'country', 'password', 'password_confirm',
            'is_fiiniix_employee', 'department', 'position'
        ]
    
    def validate(self, data):
        """Validate that passwords match"""
        if data['password'] != data['password_confirm']:
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})
        return data
    
    def create(self, validated_data):
        """Create user with hashed password"""
        validated_data.pop('password_confirm')
        password = validated_data.pop('password')
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user


class UserLoginSerializer(serializers.Serializer):
    """Serializer for user login"""
    identifier = serializers.CharField(max_length=255)
    password = serializers.CharField(max_length=128, write_only=True)
    
    def validate(self, data):
        """Validate login credentials"""
        identifier = data.get('identifier')
        password = data.get('password')
        
        if not identifier or not password:
            raise serializers.ValidationError("Both identifier and password are required.")
        
        # Try to find user by email, phone number, or username
        user = None
        try:
            if '@' in identifier:
                user = User.objects.get(email=identifier)
            elif identifier.isdigit():
                user = User.objects.get(phone_number=identifier)
            else:
                user = User.objects.get(username=identifier)
        except User.DoesNotExist:
            raise AuthenticationFailed('Invalid credentials')
        
        # Check password
        if not user.check_password(password):
            raise AuthenticationFailed('Invalid credentials')
        
        if not user.is_active:
            raise AuthenticationFailed('User account is disabled')
        
        data['user'] = user
        return data


class UserChangePasswordSerializer(serializers.Serializer):
    """Serializer for changing user password"""
    old_password = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True, min_length=8)
    confirm_password = serializers.CharField(required=True, min_length=8)
    
    def validate(self, data):
        """Validate that new passwords match"""
        if data['new_password'] != data['confirm_password']:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        return data


# ================================
# COMPANY USER SERIALIZERS
# ================================

class CompanyUserSerializer(serializers.ModelSerializer):
    """Serializer for CompanyUser model (company staff and admins)"""
    
    full_name = serializers.SerializerMethodField()
    user_type_display = serializers.SerializerMethodField()
    admin_level_display = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()
    
    class Meta:
        model = CompanyUser
        fields = [
            'id', 'username', 'email', 'first_name', 'last_name', 'middle_name',
            'full_name', 'phone_number', 'staff_id_number', 'country', 'postcode',
            'is_active', 'is_staff', 'is_admin', 'admin_level', 'admin_level_display',
            'user_type_display', 'company', 'company_name', 'regional_office', 
            'area_office', 'service_centre', 'staff_level', 'staff_position', 
            'profile_pic', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']
        extra_kwargs = {'password': {'write_only': True}}

    def get_full_name(self, obj):
        """Get user's full name"""
        return obj.get_full_name()
    
    def get_user_type_display(self, obj):
        """Get user type as display string"""
        return 'Admin' if obj.is_admin else 'Staff'
    
    def get_admin_level_display(self, obj):
        """Get admin level display text"""
        return obj.get_admin_level_display_text()
    
    def get_company_name(self, obj):
        """Get company name"""
        return obj.company.name if obj.company else None

    def create(self, validated_data):
        """Create a new company user"""
        password = validated_data.pop('password', None)
        user = CompanyUser(**validated_data)
        
        if password:
            user.set_password(password)
        
        user.save()
        return user

    def update(self, instance, validated_data):
        """Update an existing company user"""
        password = validated_data.pop('password', None)
        
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        
        if password:
            instance.set_password(password)
        
        instance.save()
        return instance


class CompanyUserCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating company users (for CompanyAdmins)"""
    password = serializers.CharField(write_only=True, required=True, min_length=8)
    password_confirm = serializers.CharField(write_only=True, required=True, min_length=8)
    company_id = serializers.IntegerField(write_only=True, required=True)
    
    class Meta:
        model = CompanyUser
        fields = [
            'username', 'email', 'first_name', 'last_name', 'middle_name',
            'phone_number', 'staff_id_number', 'country', 'password', 'password_confirm',
            'company_id', 'is_admin', 'admin_level', 'staff_position', 'staff_level',
            'regional_office', 'area_office', 'service_centre'
        ]
    
    def validate(self, data):
        """Validate that passwords match and company exists"""
        if data['password'] != data['password_confirm']:
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})
        
        # Check if company exists
        company_id = data.get('company_id')
        if company_id:
            try:
                from relaySystem.models import Company
                data['company'] = Company.objects.get(id=company_id)
            except Company.DoesNotExist:
                raise serializers.ValidationError({"company_id": "Company does not exist."})
        
        return data
    
    def create(self, validated_data):
        """Create company user with hashed password"""
        validated_data.pop('password_confirm')
        validated_data.pop('company_id')
        password = validated_data.pop('password')
        
        # Create company user
        company_user = CompanyUser(**validated_data)
        company_user.set_password(password)
        company_user.save()
        
        # Also create corresponding main User if it doesn't exist
        main_user, created = User.objects.get_or_create(
            phone_number=company_user.phone_number,
            defaults={
                'email': company_user.email,
                'username': company_user.username,
                'first_name': company_user.first_name,
                'last_name': company_user.last_name,
                'company': company_user.company,
                'staff_id_number': company_user.staff_id_number,
                'is_active': True,
                'is_fiiniix_employee': False,
                'staff_position': company_user.staff_position,
                'staff_level': company_user.staff_level
            }
        )
        
        if created:
            main_user.set_password(password)
            main_user.save()
        
        company_user.main_user = main_user
        company_user.save()
        
        return company_user


# ================================
# NOTIFICATION SERIALIZER
# ================================

class NotificationSerializer(serializers.ModelSerializer):
    """Serializer for Notification model"""
    
    time_ago = serializers.SerializerMethodField()
    formatted_date = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()
    
    class Meta:
        model = Notification
        fields = [
            'id', 'company', 'company_name', 'is_read', 'message', 'timestamp',
            'station_codes', 'area_office', 'time_ago', 'formatted_date'
        ]
        read_only_fields = ['id', 'timestamp']
    
    def get_time_ago(self, obj):
        """Get time ago string"""
        from django.utils.timesince import timesince
        return timesince(obj.timestamp)
    
    def get_formatted_date(self, obj):
        """Get formatted date string"""
        return obj.timestamp.strftime("%B %d, %Y at %I:%M %p")
    
    def get_company_name(self, obj):
        """Get company name"""
        return obj.company.name if obj.company else None


class NotificationMarkReadSerializer(serializers.Serializer):
    """Serializer for marking notifications as read"""
    notification_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False
    )
    mark_all = serializers.BooleanField(required=False, default=False)


# ================================
# PROFILE UPDATE SERIALIZER
# ================================

class ProfileUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating user profile"""
    
    class Meta:
        model = User
        fields = [
            'first_name', 'last_name', 'middle_name', 'phone_number',
            'country', 'postcode', 'profile_pic'
        ]
    
    def update(self, instance, validated_data):
        """Update user profile"""
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance


class CompanyProfileUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating company user profile"""
    
    class Meta:
        model = CompanyUser
        fields = [
            'first_name', 'last_name', 'middle_name', 'phone_number',
            'country', 'postcode', 'profile_pic', 'staff_position', 
            'staff_level', 'regional_office', 'area_office', 'service_centre'
        ]
    
    def update(self, instance, validated_data):
        """Update company user profile"""
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        
        # Update linked main user if exists
        if instance.main_user:
            instance.main_user.first_name = instance.first_name
            instance.main_user.last_name = instance.last_name
            instance.main_user.save()
        
        return instance


# ================================
# TOKEN SERIALIZER
# ================================

class AuthTokenSerializer(serializers.Serializer):
    """Serializer for authentication token"""
    identifier = serializers.CharField()
    password = serializers.CharField(style={'input_type': 'password'})
    
    def validate(self, attrs):
        identifier = attrs.get('identifier')
        password = attrs.get('password')
        
        if identifier and password:
            # Try to authenticate user
            from django.contrib.auth import authenticate
            user = authenticate(username=identifier, password=password)
            
            if not user:
                # Try to find by email or phone number
                try:
                    if '@' in identifier:
                        user_obj = User.objects.get(email=identifier)
                    elif identifier.isdigit():
                        user_obj = User.objects.get(phone_number=identifier)
                    else:
                        user_obj = User.objects.get(username=identifier)
                    
                    if user_obj.check_password(password):
                        user = user_obj
                except User.DoesNotExist:
                    pass
            
            if not user:
                msg = 'Unable to log in with provided credentials.'
                raise serializers.ValidationError(msg, code='authorization')
        else:
            msg = 'Must include "identifier" and "password".'
            raise serializers.ValidationError(msg, code='authorization')
        
        attrs['user'] = user
        return attrs


# ================================
# STATE AND LGA SERIALIZERS
# ================================

class StateSerializer(serializers.ModelSerializer):
    """Serializer for State model"""
    
    class Meta:
        model = State
        fields = ['id', 'company', 'stateName', 'slug']


class LGASerializer(serializers.ModelSerializer):
    """Serializer for LGA model"""
    state_name = serializers.CharField(source='state.stateName', read_only=True)
    
    class Meta:
        model = LGA
        fields = ['id', 'company', 'state', 'state_name', 'localGovName', 'slug']


# ================================
# HELPER SERIALIZERS
# ================================

class CompanyUserBriefSerializer(serializers.ModelSerializer):
    """Brief serializer for CompanyUser (limited fields)"""
    
    class Meta:
        model = CompanyUser
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 
                 'staff_id_number', 'is_admin', 'staff_position']


class UserBriefSerializer(serializers.ModelSerializer):
    """Brief serializer for User (limited fields)"""
    
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 
                 'staff_id_number', 'is_fiiniix_employee']

