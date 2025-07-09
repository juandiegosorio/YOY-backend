# AWS S3 Security Configuration for JOY Application

## Overview
This document outlines the security structure for AWS S3 video storage in the JOY application.

## S3 Bucket Structure
```
joy-videos/
├── users/{user_id}/{role}/           # User-specific uploads (legacy)
└── {therapist_id}/{patient_id}/      # Therapist/Patient structure (current)
```

## Required S3 CORS Configuration

**CRITICAL**: Add this CORS configuration to your S3 bucket to allow direct frontend uploads:

```json
[
    {
        "AllowedHeaders": [
            "*"
        ],
        "AllowedMethods": [
            "GET",
            "PUT",
            "POST",
            "DELETE"
        ],
        "AllowedOrigins": [
            "http://localhost:8080",
            "http://localhost:5173",
            "https://your-production-domain.com",
            "https://*.ngrok-free.app"
        ],
        "ExposeHeaders": [
            "ETag"
        ],
        "MaxAgeSeconds": 3600
    }
]
```

**How to apply CORS configuration:**
1. Go to AWS S3 Console
2. Select your `joy-videos` bucket
3. Go to "Permissions" tab
4. Scroll to "Cross-origin resource sharing (CORS)"
5. Click "Edit" and paste the JSON above
6. Save changes

# AWS S3 Router Security Documentation

## 🔐 Security Features Implemented

### 1. **Authentication Required**
- All endpoints require valid JWT authentication
- No anonymous access to any S3 operations
- Uses the same `get_current_user` dependency as other routers

### 2. **Role-Based Access Control (RBAC)**

#### **Therapists (terapeuta)**
- ✅ Can upload files (organized in their user folder)
- ✅ Can download any file from the bucket
- ✅ Can delete any file from the bucket
- ✅ Can list all bucket contents
- ✅ Can check S3 health status

#### **Patients (paciente)**
- ✅ Can upload files (organized in their user folder)
- ✅ Can download only their own files
- ✅ Can delete only their own files
- ✅ Can list only their own files
- ❌ Cannot check S3 health status

### 3. **File Organization Structure**
```
bucket-name/
├── users/
│   ├── {user_id_1}/
│   │   ├── terapeuta/
│   │   │   ├── documents/
│   │   │   ├── videos/
│   │   │   └── {uuid}.pdf
│   │   └── paciente/
│   │       ├── exercises/
│   │       └── {uuid}.mp4
│   └── {user_id_2}/
│       └── paciente/
│           └── {uuid}.jpg
```

### 4. **Security Checks**

#### **Upload Security**
- Files are automatically organized by user ID
- Path structure: `users/{user_id}/{role}/{optional_subfolder}/`
- Prevents users from uploading to other users' directories

#### **Download Security**
- Patients can only access files starting with `users/{their_id}/`
- Therapists can access any file in the bucket
- File existence is verified before generating presigned URL

#### **Delete Security**
- Same access control as download
- Patients can only delete their own files
- Therapists can delete any file

#### **List Security**
- Patients see only files with prefix `users/{their_id}/`
- Therapists can see all files or use custom prefixes
- Automatic prefix enforcement for patients

### 5. **Environment Variables Required**
```env
AWS_ACCESS_KEY_ID=your_access_key
AWS_SECRET_ACCESS_KEY=your_secret_key
AWS_REGION=us-east-2
S3_BUCKET_NAME=your-bucket-name
S3_PRESIGNED_URL_EXPIRATION=3600
```

### 6. **API Endpoints**

#### **POST /aws-s3/presigned-upload-url**
- Generates secure upload URLs
- Automatically includes user-specific path
- Requires authentication

#### **POST /aws-s3/presigned-download-url**
- Generates secure download URLs
- Enforces file access permissions
- Requires authentication

#### **GET /aws-s3/bucket-contents**
- Lists files based on user role
- Automatic prefix filtering for patients
- Requires authentication

#### **DELETE /aws-s3/object**
- Deletes files with permission check
- Role-based access control
- Requires authentication

#### **GET /aws-s3/health**
- Health check endpoint
- Therapists only
- Requires authentication

## 🚨 Security Considerations

### **What's Protected:**
1. **No anonymous access** - All endpoints require authentication
2. **User isolation** - Patients can only access their own files
3. **Role-based permissions** - Different access levels for therapists vs patients
4. **Automatic path enforcement** - Files are organized by user ID automatically
5. **Secure file keys** - UUID-based filenames prevent guessing

### **Best Practices:**
1. **Always use HTTPS** in production
2. **Rotate AWS credentials** regularly
3. **Monitor S3 access logs** for unusual activity
4. **Set appropriate bucket policies** at AWS level
5. **Use IAM roles** instead of access keys when possible

### **Important Notes:**
- Presigned URLs expire after the configured time (default: 1 hour)
- File paths are automatically secured - users cannot override this
- Therapists have elevated permissions to manage all patient files
- All operations are logged through FastAPI's standard logging

## 🔧 Integration with Existing Auth System

The router integrates seamlessly with your existing authentication system:
- Uses the same JWT tokens as other endpoints
- Respects the same user roles (terapeuta/paciente)
- Follows the same error handling patterns
- Maintains consistency with your API design

This ensures that S3 operations are as secure as the rest of your application. 