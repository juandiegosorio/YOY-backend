from fastapi import APIRouter, HTTPException, Depends
from typing import List
from datetime import datetime
from shared.config.database import get_supabase_client
from shared.models.base import PacienteEjercicio, PacienteEjercicioCreate, ExerciseCompletionUpdate, ModuleProgress, PatientProgress
from supabase import Client
from app.api.v1.auth import get_current_user

router = APIRouter(
    prefix="/paciente-ejercicios",
    tags=["paciente-ejercicios"]
)

@router.post("/", response_model=PacienteEjercicio)
async def create_paciente_ejercicio(paciente_ejercicio: PacienteEjercicioCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if the relationship already exists
        response = supabase.table("paciente_ejercicio").select("*").eq("paciente_id", paciente_ejercicio.paciente_id).eq("ejercicio_id", paciente_ejercicio.ejercicio_id).execute()
        if response.data:
            raise HTTPException(status_code=400, detail="This exercise is already assigned to this patient")

        # Check if paciente exists
        paciente = supabase.table("paciente").select("id").eq("id", paciente_ejercicio.paciente_id).execute()
        if not paciente.data:
            raise HTTPException(status_code=404, detail="Patient not found")

        # Check if ejercicio exists
        ejercicio = supabase.table("ejercicio").select("id").eq("id", paciente_ejercicio.ejercicio_id).execute()
        if not ejercicio.data:
            raise HTTPException(status_code=404, detail="Exercise not found")

        response = supabase.table("paciente_ejercicio").insert(paciente_ejercicio.model_dump()).execute()
        return response.data[0]
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/", response_model=List[PacienteEjercicio])
async def read_paciente_ejercicios(skip: int = 0, limit: int = 100, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("paciente_ejercicio").select("*").range(skip, skip + limit - 1).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/paciente/{paciente_id}", response_model=List[PacienteEjercicio])
async def read_paciente_ejercicios_by_paciente(paciente_id: str, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if paciente exists
        paciente = supabase.table("paciente").select("id").eq("id", paciente_id).execute()
        if not paciente.data:
            raise HTTPException(status_code=404, detail="Patient not found")

        response = supabase.table("paciente_ejercicio").select("*").eq("paciente_id", paciente_id).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/ejercicio/{ejercicio_id}", response_model=List[PacienteEjercicio])
async def read_paciente_ejercicios_by_ejercicio(ejercicio_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if ejercicio exists
        ejercicio = supabase.table("ejercicio").select("id").eq("id", ejercicio_id).execute()
        if not ejercicio.data:
            raise HTTPException(status_code=404, detail="Exercise not found")

        response = supabase.table("paciente_ejercicio").select("*").eq("ejercicio_id", ejercicio_id).execute()
        return response.data
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/{id}", response_model=PacienteEjercicio)
async def update_paciente_ejercicio(id: int, paciente_ejercicio: PacienteEjercicioCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("paciente_ejercicio").update(paciente_ejercicio.model_dump()).eq("id", id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="PacienteEjercicio not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/paciente/{paciente_id}/ejercicio/{ejercicio_id}")
async def delete_paciente_ejercicio(paciente_id: str, ejercicio_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("paciente_ejercicio").delete().eq("paciente_id", paciente_id).eq("ejercicio_id", ejercicio_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Patient-Exercise relationship not found")
        return {"message": "Patient-Exercise relationship deleted successfully"}
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# New completion tracking endpoints
@router.patch("/pacientes/{paciente_id}/ejercicios/{ejercicio_id}/completar")
async def mark_exercise_completed(
    paciente_id: str, 
    ejercicio_id: int, 
    completion_data: ExerciseCompletionUpdate,
    supabase: Client = Depends(get_supabase_client)
):
    try:
        # Convert user ID to patient ID if needed
        # First try to use the provided ID as patient ID directly
        patient_check = supabase.table("paciente").select("id").eq("id", paciente_id).execute()
        
        if not patient_check.data:
            # If not found, try to find patient by user_id (in case frontend passes user.id)
            patient_by_user = supabase.table("paciente").select("id").eq("user_id", paciente_id).execute()
            if not patient_by_user.data:
                raise HTTPException(status_code=404, detail="Patient not found")
            paciente_id = patient_by_user.data[0]['id']
        
        # Check if the exercise is assigned to the patient
        assignment = supabase.table("paciente_ejercicio").select("*").eq("paciente_id", paciente_id).eq("ejercicio_id", ejercicio_id).execute()
        
        if not assignment.data:
            # Auto-create the assignment if it doesn't exist (for module exercises)
            # First verify the exercise exists
            exercise_check = supabase.table("ejercicio").select("id").eq("id", ejercicio_id).execute()
            if not exercise_check.data:
                raise HTTPException(status_code=404, detail="Exercise not found")
            
            # Create the assignment
            new_assignment = {
                "paciente_id": paciente_id,
                "ejercicio_id": ejercicio_id,
                "asignado_en": datetime.now().isoformat(),
                "completado": False,
                "fecha_completado": None,
                "notas_paciente": None
            }
            
            create_response = supabase.table("paciente_ejercicio").insert(new_assignment).execute()
            if not create_response.data:
                raise HTTPException(status_code=400, detail="Failed to create exercise assignment")

        # Update completion status
        update_data = completion_data.model_dump()
        if completion_data.completado:
            update_data["fecha_completado"] = datetime.now().isoformat()
        else:
            update_data["fecha_completado"] = None
            update_data["notas_paciente"] = None  # Clear notes when uncompleting

        response = supabase.table("paciente_ejercicio").update(update_data).eq("paciente_id", paciente_id).eq("ejercicio_id", ejercicio_id).execute()
        
        if not response.data:
            raise HTTPException(status_code=404, detail="Failed to update exercise completion")
            
        return response.data[0]
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.patch("/pacientes/{paciente_id}/ejercicios/{ejercicio_id}/desmarcar")
async def unmark_exercise_completed(
    paciente_id: str, 
    ejercicio_id: int,
    supabase: Client = Depends(get_supabase_client)
):
    try:
        # Convert user ID to patient ID if needed
        # First try to use the provided ID as patient ID directly
        patient_check = supabase.table("paciente").select("id").eq("id", paciente_id).execute()
        
        if not patient_check.data:
            # If not found, try to find patient by user_id (in case frontend passes user.id)
            patient_by_user = supabase.table("paciente").select("id").eq("user_id", paciente_id).execute()
            if not patient_by_user.data:
                raise HTTPException(status_code=404, detail="Patient not found")
            paciente_id = patient_by_user.data[0]['id']
        
        # Check if the exercise is assigned to the patient
        assignment = supabase.table("paciente_ejercicio").select("*").eq("paciente_id", paciente_id).eq("ejercicio_id", ejercicio_id).execute()
        
        if not assignment.data:
            # Auto-create the assignment if it doesn't exist (for module exercises)
            # First verify the exercise exists
            exercise_check = supabase.table("ejercicio").select("id").eq("id", ejercicio_id).execute()
            if not exercise_check.data:
                raise HTTPException(status_code=404, detail="Exercise not found")
            
            # Create the assignment
            new_assignment = {
                "paciente_id": paciente_id,
                "ejercicio_id": ejercicio_id,
                "asignado_en": datetime.now().isoformat(),
                "completado": False,
                "fecha_completado": None,
                "notas_paciente": None
            }
            
            create_response = supabase.table("paciente_ejercicio").insert(new_assignment).execute()
            if not create_response.data:
                raise HTTPException(status_code=400, detail="Failed to create exercise assignment")

        # Update completion status to false
        update_data = {
            "completado": False,
            "fecha_completado": None,
            "notas_paciente": None
        }

        response = supabase.table("paciente_ejercicio").update(update_data).eq("paciente_id", paciente_id).eq("ejercicio_id", ejercicio_id).execute()
        
        if not response.data:
            raise HTTPException(status_code=404, detail="Failed to update exercise completion")
            
        return response.data[0]
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/pacientes/{paciente_id}/ejercicios/progreso")
async def get_patient_exercise_progress(
    paciente_id: str,
    supabase: Client = Depends(get_supabase_client)
):
    try:
        # Get all exercises assigned to the patient with completion status
        response = supabase.table("paciente_ejercicio").select("""
            *,
            ejercicio:ejercicio_id (
                id,
                titulo,
                descripcion,
                categoria,
                archivo_url,
                fecha_creacion
            )
        """).eq("paciente_id", paciente_id).execute()
        
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/pacientes/{paciente_id}/ejercicios/unified")
async def get_unified_patient_exercises(
    paciente_id: str,
    supabase: Client = Depends(get_supabase_client)
):
    try:
        # Convert user ID to patient ID if needed
        patient_check = supabase.table("paciente").select("id").eq("id", paciente_id).execute()
        
        if not patient_check.data:
            # If not found, try to find patient by user_id (in case frontend passes user.id)
            patient_by_user = supabase.table("paciente").select("id").eq("user_id", paciente_id).execute()
            if not patient_by_user.data:
                raise HTTPException(status_code=404, detail="Patient not found")
            paciente_id = patient_by_user.data[0]['id']
        
        unified_exercises = []
        
        # 1. Get all modules assigned to the patient
        assigned_modules = supabase.table("paciente_modulo").select("*").eq("paciente_id", paciente_id).execute()
        
        # Get module details and exercises from assigned modules
        module_exercise_ids = set()  # Track which exercises come from modules
        modules_dict = {}
        
        if assigned_modules.data:
            # Get module details
            module_ids = [mod["modulo_id"] for mod in assigned_modules.data]
            modules_response = supabase.table("modulo").select("id, titulo").in_("id", module_ids).execute()
            modules_dict = {mod["id"]: mod for mod in modules_response.data}
        
        # 2. Add MODULE exercises first
        for module_assignment in assigned_modules.data:
            module_id = module_assignment["modulo_id"]
            module = modules_dict.get(module_id)
            if not module:
                continue
            module_name = module["titulo"]
            
            # Get exercises in this module
            module_exercises = supabase.table("modulo_ejercicio").select("*").eq("modulo_id", module_id).order("orden").execute()
            
            if module_exercises.data:
                exercise_ids = [ex["ejercicio_id"] for ex in module_exercises.data]
                module_exercise_ids.update(exercise_ids)  # Track these as module exercises
                
                # Get exercise details
                exercises_response = supabase.table("ejercicio").select("*").in_("id", exercise_ids).execute()
                exercises_dict = {ex["id"]: ex for ex in exercises_response.data}
                
                # Get completion status for these exercises
                completion_response = supabase.table("paciente_ejercicio").select("*").eq("paciente_id", paciente_id).in_("ejercicio_id", exercise_ids).execute()
                completion_dict = {comp["ejercicio_id"]: comp for comp in completion_response.data}
                
                # Build module exercises
                for module_ex in module_exercises.data:
                    exercise_id = module_ex["ejercicio_id"]
                    exercise = exercises_dict.get(exercise_id)
                    completion_info = completion_dict.get(exercise_id)
                    
                    if exercise:
                        unified_exercises.append({
                            "id": exercise["id"],
                            "titulo": exercise["titulo"],
                            "descripcion": exercise.get("descripcion"),
                            "categoria": exercise.get("categoria"),
                            "archivo_url": exercise.get("archivo_url"),
                            "fecha_creacion": exercise["fecha_creacion"],
                            "asignado_en": completion_info.get("asignado_en") if completion_info else module_assignment["asignado_en"],
                            "completado": completion_info.get("completado", False) if completion_info else False,
                            "fecha_completado": completion_info.get("fecha_completado") if completion_info else None,
                            "notas_paciente": completion_info.get("notas_paciente") if completion_info else None,
                            "source": "module",
                            "moduleId": module_id,
                            "moduleName": module_name,
                            "moduleOrder": module_ex.get("orden")
                        })
        
        # 3. Add INDIVIDUAL exercises (those NOT in any assigned module)
        individual_assignments = supabase.table("paciente_ejercicio").select("*").eq("paciente_id", paciente_id).execute()
        
        if individual_assignments.data:
            # Filter out exercises that come from modules
            individual_exercise_ids = [assignment["ejercicio_id"] for assignment in individual_assignments.data 
                                      if assignment["ejercicio_id"] not in module_exercise_ids]
            
            if individual_exercise_ids:
                # Get exercise details for individual exercises
                exercises_response = supabase.table("ejercicio").select("*").in_("id", individual_exercise_ids).execute()
                exercises_dict = {ex["id"]: ex for ex in exercises_response.data}
                
                # Add individual exercises
                for assignment in individual_assignments.data:
                    exercise_id = assignment["ejercicio_id"]
                    if exercise_id not in module_exercise_ids:  # Only true individual exercises
                        exercise = exercises_dict.get(exercise_id)
                        if exercise:
                            unified_exercises.append({
                                "id": exercise["id"],
                                "titulo": exercise["titulo"],
                                "descripcion": exercise.get("descripcion"),
                                "categoria": exercise.get("categoria"),
                                "archivo_url": exercise.get("archivo_url"),
                                "fecha_creacion": exercise["fecha_creacion"],
                                "asignado_en": assignment["asignado_en"],
                                "completado": assignment.get("completado", False),
                                "fecha_completado": assignment.get("fecha_completado"),
                                "notas_paciente": assignment.get("notas_paciente"),
                                "source": "individual",
                                "moduleId": None,
                                "moduleName": None,
                                "moduleOrder": None
                            })
        
        # Sort by assignment date (newest first)
        unified_exercises.sort(key=lambda x: x["asignado_en"], reverse=True)
        
        return unified_exercises
        
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/modulos/{modulo_id}/ejercicios")
async def get_module_exercises_for_patient(
    modulo_id: int,
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    try:
        # Only allow patients to access their own module exercises
        if current_user.get('role') != "paciente":
            raise HTTPException(status_code=403, detail="Only patients can access their module exercises")
        
        # Get patient ID from user ID (same pattern as the working modules endpoint)
        user_id = current_user['id']
        patient_result = supabase.table("paciente").select("id").eq("user_id", user_id).execute()
        if not patient_result.data:
            raise HTTPException(status_code=404, detail="Patient record not found for this user")
        
        paciente_id = patient_result.data[0]['id']
        
        # Verify that the module is assigned to the patient
        module_assignment = supabase.table("paciente_modulo").select("*").eq("paciente_id", paciente_id).eq("modulo_id", modulo_id).execute()
        if not module_assignment.data:
            raise HTTPException(status_code=404, detail="Module not assigned to this patient")
        
        # Get all exercises in the module (without join to avoid the error)
        module_exercises = supabase.table("modulo_ejercicio").select("*").eq("modulo_id", modulo_id).order("orden").execute()
        
        if not module_exercises.data:
            return []
        
        exercise_ids = [ex["ejercicio_id"] for ex in module_exercises.data]
        
        # Get exercise details separately
        exercises_response = supabase.table("ejercicio").select("*").in_("id", exercise_ids).execute()
        exercises_dict = {ex["id"]: ex for ex in exercises_response.data}
        
        # Get completion status for these exercises for the patient
        completion_response = supabase.table("paciente_ejercicio").select("*").eq("paciente_id", paciente_id).in_("ejercicio_id", exercise_ids).execute()
        completion_dict = {comp["ejercicio_id"]: comp for comp in completion_response.data}
        
        # Build the response with exercise details and completion status
        result = []
        for module_ex in module_exercises.data:
            exercise_id = module_ex["ejercicio_id"]
            exercise = exercises_dict.get(exercise_id)
            completion_info = completion_dict.get(exercise_id)
            
            # Show all exercises in the module, indicate assignment status
            if exercise:
                exercise_data = {
                    "id": exercise["id"],
                    "titulo": exercise["titulo"],
                    "descripcion": exercise.get("descripcion"),
                    "categoria": exercise.get("categoria"),
                    "archivo_url": exercise.get("archivo_url"),
                    "fecha_creacion": exercise["fecha_creacion"],
                    "asignado_en": completion_info.get("asignado_en") if completion_info else None,
                    "completado": completion_info.get("completado", False) if completion_info else False,
                    "fecha_completado": completion_info.get("fecha_completado") if completion_info else None,
                    "notas_paciente": completion_info.get("notas_paciente") if completion_info else None,
                    "asignado": bool(completion_info)  # True if assigned to patient
                }
                result.append(exercise_data)
        
        return result
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/pacientes/{paciente_id}/modulos/{modulo_id}/progreso", response_model=ModuleProgress)
async def get_module_progress(
    paciente_id: str,
    modulo_id: int,
    supabase: Client = Depends(get_supabase_client)
):
    try:
        # Get module info
        module_response = supabase.table("modulo").select("id, titulo").eq("id", modulo_id).execute()
        if not module_response.data:
            raise HTTPException(status_code=404, detail="Module not found")
        
        module = module_response.data[0]
        
        # Get all exercises in the module and their completion status for the patient
        exercises_response = supabase.table("modulo_ejercicio").select("""
            *,
            ejercicio:ejercicio_id (
                id,
                titulo,
                descripcion,
                categoria,
                archivo_url
            )
        """).eq("modulo_id", modulo_id).order("orden").execute()
        
        if not exercises_response.data:
            return ModuleProgress(
                modulo_id=modulo_id,
                modulo_titulo=module["titulo"],
                total_ejercicios=0,
                ejercicios_completados=0,
                porcentaje_progreso=0.0,
                ejercicios=[]
            )
        
        exercises = exercises_response.data
        exercise_ids = [ex["ejercicio_id"] for ex in exercises]
        
        # Get completion status for these exercises for the patient
        completion_response = supabase.table("paciente_ejercicio").select("*").eq("paciente_id", paciente_id).in_("ejercicio_id", exercise_ids).execute()
        
        completion_dict = {comp["ejercicio_id"]: comp for comp in completion_response.data}
        
        # Build exercise list with completion status
        exercise_list = []
        completed_count = 0
        
        for ex in exercises:
            exercise_data = ex["ejercicio"]
            completion_info = completion_dict.get(ex["ejercicio_id"], {})
            
            exercise_item = {
                "id": exercise_data["id"],
                "titulo": exercise_data["titulo"],
                "descripcion": exercise_data.get("descripcion"),
                "categoria": exercise_data.get("categoria"),
                "archivo_url": exercise_data.get("archivo_url"),
                "orden": ex.get("orden"),
                "completado": completion_info.get("completado", False),
                "fecha_completado": completion_info.get("fecha_completado"),
                "notas_paciente": completion_info.get("notas_paciente"),
                "asignado": bool(completion_info)  # True if assigned to patient
            }
            
            exercise_list.append(exercise_item)
            
            if completion_info.get("completado", False):
                completed_count += 1
        
        total_exercises = len(exercises)
        progress_percentage = (completed_count / total_exercises * 100) if total_exercises > 0 else 0
        
        return ModuleProgress(
            modulo_id=modulo_id,
            modulo_titulo=module["titulo"],
            total_ejercicios=total_exercises,
            ejercicios_completados=completed_count,
            porcentaje_progreso=round(progress_percentage, 2),
            ejercicios=exercise_list
        )
        
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/pacientes/{paciente_id}/modulos/progreso", response_model=PatientProgress)
async def get_all_module_progress(
    paciente_id: str,
    supabase: Client = Depends(get_supabase_client)
):
    try:
        # Get all modules assigned to the patient
        modules_response = supabase.table("paciente_modulo").select("""
            *,
            modulo:modulo_id (
                id,
                titulo,
                descripcion
            )
        """).eq("paciente_id", paciente_id).execute()
        
        module_progress_list = []
        total_exercises_assigned = 0
        total_exercises_completed = 0
        
        for module_assignment in modules_response.data:
            module_id = module_assignment["modulo"]["id"]
            
            # Get progress for each module
            module_progress = await get_module_progress(paciente_id, module_id, supabase)
            module_progress_list.append(module_progress)
            
            # Only count exercises that are assigned to the patient
            assigned_exercises = [ex for ex in module_progress.ejercicios if ex["asignado"]]
            completed_exercises = [ex for ex in assigned_exercises if ex["completado"]]
            
            total_exercises_assigned += len(assigned_exercises)
            total_exercises_completed += len(completed_exercises)
        
        # Calculate overall progress
        overall_progress = (total_exercises_completed / total_exercises_assigned * 100) if total_exercises_assigned > 0 else 0
        
        return PatientProgress(
            total_ejercicios_asignados=total_exercises_assigned,
            total_ejercicios_completados=total_exercises_completed,
            porcentaje_total=round(overall_progress, 2),
            modulos_progreso=module_progress_list
        )
        
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) 